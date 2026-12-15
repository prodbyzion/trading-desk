"""Trend Rotation bot - Trading 212 DEMO only.

Runs every US trading day (GitHub Actions). Once a month it rotates into the
top-N ETFs by 6-month momentum that are above their 10-month average; every
position gets a stop order at the broker.

MODE=check  (default) read-only: account, ETF availability, signal, planned orders
MODE=trade  places orders in the demo account

Safety walls:
- demo environment only (the API client refuses anything else)
- only trades the strategy watchlist; refuses if a pie ticker is on it
- only sells positions it opened itself (tracked in state/rotation_state.json)
- never sells more than it bought, never uses more than its budget
- kill switch: stale data, rejected order, big fill deviation, too many orders
  -> pauses itself (state file "paused": true) and sends a Telegram message
"""
from __future__ import annotations

import csv
import json
import math
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import requests
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from desk import data as desk_data  # noqa: E402
from desk.rotation import ranking, targets as compute_targets  # noqa: E402

STATE_FILE = ROOT / "state" / "rotation_state.json"
JOURNAL_FILE = ROOT / "journal" / "rotation_journal.csv"
JOURNAL_COLS = ["time_utc", "mode", "action", "symbol", "t212_ticker", "quantity",
                "ref_price_usd", "stop_usd", "order_id", "status", "note"]
NY = ZoneInfo("America/New_York")


# ------------------------------------------------------------------- helpers
class Kill(Exception):
    """Stops the bot and pauses it until a human resumes it."""


def notify(text: str) -> None:
    token, chat = os.environ.get("TELEGRAM_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    print(f"[notify] {text}")
    if not token or not chat:
        return
    try:
        requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                      json={"chat_id": chat, "text": text}, timeout=20)
    except requests.RequestException as err:
        print(f"Telegram failed: {err}")


def load_state() -> dict:
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text())
    return {"paused": False, "pause_reason": "", "last_rebalance": None, "holdings": {}}


def save_state(state: dict) -> None:
    STATE_FILE.parent.mkdir(exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n")


def journal(rows: list[dict]) -> None:
    if not rows:
        return
    JOURNAL_FILE.parent.mkdir(exist_ok=True)
    new = not JOURNAL_FILE.exists()
    with JOURNAL_FILE.open("a", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=JOURNAL_COLS)
        if new:
            w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in JOURNAL_COLS})


def floor_dp(x: float, dp: int) -> float:
    f = 10 ** dp
    return math.floor(x * f) / f


def session_info(now_ny: datetime):
    import exchange_calendars as xcals

    cal = xcals.get_calendar("XNYS")
    today = pd.Timestamp(now_ny.date())
    is_session = bool(cal.is_session(today))
    prev = cal.previous_session(today) if is_session else cal.date_to_session(today, direction="previous")
    prev = pd.Timestamp(prev)
    if prev.tzinfo is not None:
        prev = prev.tz_localize(None)
    return today, is_session, prev.normalize()


def usd_rate(currency: str) -> float:
    """How many account-currency units one USD buys."""
    if currency == "USD":
        return 1.0
    import yfinance as yf

    hist = yf.Ticker(f"USD{currency}=X").history(period="5d")
    if hist.empty:
        raise Kill(f"No USD/{currency} exchange rate")
    return float(hist["Close"].iloc[-1])


def wait_fill(client, order_id, tries: int = 8) -> dict:
    order = {}
    for _ in range(tries):
        order = client.order(order_id)
        if order.get("status") in ("FILLED", "REJECTED", "CANCELLED"):
            return order
        time.sleep(3)
    return order


# ---------------------------------------------------------------------- main
def main() -> int:
    mode = os.environ.get("MODE", "check").strip().lower()
    env = os.environ.get("T212_ENV", "demo").strip().lower()
    if env != "demo":
        print("ERROR: T212_ENV must be 'demo'. Live trading is not built yet (Phase 7).")
        return 1
    if mode not in ("check", "trade"):
        print(f"ERROR: MODE must be 'check' or 'trade', not {mode!r}")
        return 1

    cfg = yaml.safe_load((ROOT / "config" / "desk_rules.yaml").read_text())
    scfg = cfg["strategies"]["trend"]
    bcfg = cfg["rotation_bot"]
    sig = scfg["signal"]
    watch = list(scfg["watchlist"])
    clash = set(watch) & set(cfg["universe"]["pie_blocklist"])
    if clash:
        print(f"ERROR: pie tickers on the watchlist: {sorted(clash)}")
        return 1

    state = load_state()
    rows: list[dict] = []
    lines: list[str] = []
    now = datetime.now(timezone.utc)
    stamp = now.strftime("%Y-%m-%d %H:%M")

    ranking_table = None
    for var in ("T212_API_KEY", "T212_API_SECRET"):
        if not os.environ.get(var):
            print(f"ERROR: GitHub secret {var} is missing")
            return 1

    def log(action, symbol="", **kw):
        rows.append(dict(time_utc=stamp, mode=mode, action=action, symbol=symbol, **kw))

    try:
        if state.get("paused") and mode == "trade":
            notify(f"Desk bot is PAUSED ({state.get('pause_reason')}). "
                   "Set \"paused\": false in state/rotation_state.json to resume.")
            return 0

        today, is_session, prev_session = session_info(now.astimezone(NY))
        if mode == "trade" and not is_session:
            print(f"{today.date()}: US market closed, nothing to do.")
            return 0

        # ---- market data (completed days only) and signal
        start = (today - pd.DateOffset(years=2)).strftime("%Y-%m-%d")
        closes = pd.DataFrame({t: desk_data.load(t, start)["Close"] for t in watch}).sort_index()
        closes = closes[closes.index < today].ffill()
        last_bar = closes.index[-1]
        if last_bar < prev_session:
            msg = f"Stale data: last bar {last_bar.date()}, expected {prev_session.date()}"
            if mode == "trade":
                raise Kill(msg)
            lines.append(f"WARNING {msg}")
        table = ranking(closes, sig)
        ranking_table = table
        target = compute_targets(closes, sig)

        # ---- broker
        from desk.t212 import T212

        client = T212(os.environ["T212_API_KEY"], os.environ["T212_API_SECRET"], env)
        summary = client.summary()
        currency = summary.get("currency", "USD")
        cash = float(summary.get("cash", {}).get("availableToTrade", 0))
        instruments = client.instruments()
        by_ticker = {i["ticker"]: i for i in instruments}
        t212 = {}
        for sym in watch:
            cand = by_ticker.get(f"{sym}_US_EQ")
            if cand is None:
                cand = next((i for i in instruments if i.get("shortName") == sym
                             and i.get("currencyCode") == "USD"), None)
            if cand:
                t212[sym] = cand["ticker"]
        missing = [s for s in watch if s not in t212]
        fx = usd_rate(currency)
        positions = {p["instrument"]["ticker"]: p for p in client.positions()}

        lines += [
            f"Mode: {mode} | account {currency} | free cash {cash:,.2f} | USD->{currency} {fx:.4f}",
            f"Signal date: {last_bar.date()} | target: {', '.join(target) or 'all cash'}",
            f"Not available at Trading 212: {', '.join(missing) or 'none'}",
        ]

        # ---- reconcile: positions the bot holds that are gone at the broker (stop hit)
        for sym, h in list(state["holdings"].items()):
            pos = positions.get(h["t212"])
            if pos is None or float(pos.get("quantity", 0)) <= 1e-9:
                log("closed at broker", sym, t212_ticker=h["t212"], quantity=h["qty"],
                    stop_usd=h.get("stop_px"), status="gone", note="stop hit or closed manually")
                lines.append(f"{sym}: position gone (stop hit?), slot stays in cash until next month")
                del state["holdings"][sym]

        month = today.strftime("%Y-%m")
        due = state.get("last_rebalance") != month
        held = set(state["holdings"])
        to_sell = sorted(held - set(target)) if due else []
        to_buy = [s for s in target if s not in held and s in t212] if due else []
        budget = float(bcfg["budget"])
        slot = budget / max(1, int(sig["top_n"]))
        lines.append(f"Rebalance due: {'yes' if due else 'no'} | sell: {to_sell or '-'} | buy: {to_buy or '-'}"
                     f" | slot {slot:,.0f} {currency}")

        if mode == "check":
            notify("Desk bot CHECK OK\n" + "\n".join(lines))
            return 0

        # ================= TRADE MODE (demo) =================
        orders = 0

        def count_order():
            nonlocal orders
            orders += 1
            if orders > int(bcfg["max_orders_per_run"]):
                raise Kill("Too many orders in one run")

        # ---- sells first
        for sym in to_sell:
            h = state["holdings"][sym]
            if h.get("stop_order_id"):
                try:
                    client.cancel(h["stop_order_id"])
                except Exception as err:  # noqa: BLE001 - may already be gone
                    print(f"cancel stop {sym}: {err}")
                time.sleep(2)
            pos = {p["instrument"]["ticker"]: p for p in client.positions()}.get(h["t212"])
            avail = float(pos.get("quantityAvailableForTrading", 0)) if pos else 0.0
            qty = floor_dp(min(float(h["qty"]), avail), 6)
            if qty <= 0:
                raise Kill(f"{sym}: nothing available to sell (pie or pending order?)")
            count_order()
            o = client.market(h["t212"], -qty)
            o = wait_fill(client, o["id"])
            if o.get("status") != "FILLED":
                raise Kill(f"{sym}: sell order {o.get('status')}")
            log("sell (rotation)", sym, t212_ticker=h["t212"], quantity=qty,
                ref_price_usd=round(float(closes[sym].iloc[-1]), 4), order_id=o.get("id"), status="FILLED")
            del state["holdings"][sym]
            lines.append(f"SOLD {sym} {qty}")

        if to_sell:
            time.sleep(6)
            cash = float(client.summary().get("cash", {}).get("availableToTrade", 0))

        # ---- buys
        stop_frac = float(scfg["exits"]["disaster_stop_pct"]) / 100
        buffer = 1 - float(bcfg["cash_buffer_pct"]) / 100
        for sym in to_buy:
            spend = min(slot, cash * buffer)
            if spend < float(bcfg["min_order_value"]):
                lines.append(f"{sym}: skipped, only {spend:,.2f} {currency} free")
                continue
            ref = float(closes[sym].iloc[-1])
            filled = None
            for dp in (4, 2, 0):
                qty = floor_dp(spend / fx / ref, dp)
                if qty <= 0:
                    continue
                count_order()
                try:
                    o = client.market(t212[sym], qty)
                except Exception as err:  # noqa: BLE001 - e.g. too many decimals
                    print(f"{sym} buy {qty} refused: {err}")
                    continue
                o = wait_fill(client, o["id"])
                if o.get("status") == "FILLED":
                    filled = (qty, o)
                    break
            if not filled:
                raise Kill(f"{sym}: buy order not filled")
            qty, o = filled
            pos = {p["instrument"]["ticker"]: p for p in client.positions()}.get(t212[sym], {})
            entry = float(pos.get("averagePricePaid") or ref)
            dev = abs(entry / ref - 1) * 100
            # record the position and protect it with a stop BEFORE any further check,
            # so a kill switch can never leave an unprotected, untracked position behind
            state["holdings"][sym] = dict(t212=t212[sym], qty=qty, entry_px=entry, stop_px=None,
                                          stop_order_id=None, entry_date=str(today.date()))
            stop_px = round(entry * (1 - stop_frac), 2)
            count_order()
            so = client.stop(t212[sym], -qty, stop_px)
            state["holdings"][sym].update(stop_px=stop_px, stop_order_id=so.get("id"))
            cash -= qty * entry * fx
            log("buy (rotation)", sym, t212_ticker=t212[sym], quantity=qty, ref_price_usd=round(ref, 4),
                stop_usd=stop_px, order_id=o.get("id"), status="FILLED",
                note=f"fill {entry:.2f}, deviation {dev:.2f}%, stop order {so.get('id')}")
            lines.append(f"BOUGHT {sym} {qty} @ ~{entry:.2f}, stop {stop_px}")
            if dev > float(bcfg["kill_fill_deviation_pct"]):
                raise Kill(f"{sym}: fill {entry:.2f} is {dev:.1f}% away from {ref:.2f} (position kept, stop placed)")

        # ---- every position must have a live stop order
        pending = {o.get("id") for o in client.pending_orders()}
        for sym, h in state["holdings"].items():
            if h.get("stop_order_id") not in pending:
                count_order()
                so = client.stop(h["t212"], -float(h["qty"]), float(h["stop_px"]))
                h["stop_order_id"] = so.get("id")
                log("stop re-placed", sym, t212_ticker=h["t212"], quantity=h["qty"],
                    stop_usd=h["stop_px"], order_id=so.get("id"), status="NEW")

        if due:
            state["last_rebalance"] = month
        if rows:
            notify("Desk bot (demo)\n" + "\n".join(lines))
        return 0

    except Kill as err:
        state["paused"] = True
        state["pause_reason"] = f"{stamp} {err}"
        log("KILL SWITCH", note=str(err))
        notify(f"KILL SWITCH: {err}\nBot paused. Check the journal, then set \"paused\": false "
               "in state/rotation_state.json to resume.")
        return 0
    finally:
        save_state(state)
        journal(rows)
        report = "\n".join(["# Desk bot run", "", *[f"- {l}" for l in lines]])
        if ranking_table is not None:
            report += "\n\n## Ranking\n\n" + format_table(ranking_table)
        print(report)
        summary_file = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary_file:
            with open(summary_file, "a") as fh:
                fh.write(report + "\n")


def format_table(t: pd.DataFrame) -> str:
    out = ["| Rank | ETF | Close | 6-month % | Above 10-month avg | Eligible |",
           "| --- | --- | --- | --- | --- | --- |"]
    for sym, r in t.iterrows():
        out.append(f"| {r['rank']} | {sym} | {r['close']:.2f} | {r['momentum_pct']:+.1f}% | "
                   f"{'yes' if r['above_trend'] else 'no'} | {'yes' if r['eligible'] else 'no'} |")
    return "\n".join(out)


if __name__ == "__main__":
    sys.exit(main())
