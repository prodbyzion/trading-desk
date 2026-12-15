"""Phase 3 backtest: Desk Signal portfolio simulation + GO / NO-GO verdict.

Run on GitHub Actions (workflow "backtest") or locally:
    python backtest/backtest.py
Writes reports/backtest_report.md, reports/trades.csv, reports/equity.csv.
"""
from __future__ import annotations

import copy
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from desk import data as desk_data  # noqa: E402
from desk.signals import compute_for  # noqa: E402

REPORTS = ROOT / "reports"


# --------------------------------------------------------------------- model
@dataclass
class Position:
    ticker: str
    entry_date: pd.Timestamp
    entry_px: float
    shares: float
    stop: float
    target: float
    entry_fee: float
    days_held: int = 0
    exit_next_open: str | None = None


@dataclass
class Result:
    trades: pd.DataFrame
    equity: pd.Series
    kill_events: list = field(default_factory=list)
    skipped_chase: int = 0
    skipped_slots: int = 0


def simulate(frames: dict[str, pd.DataFrame], cfg: dict, start: str) -> Result:
    strat = cfg["strategy"]
    scfg = cfg["strategies"][strat]
    risk, costs, ex = cfg["risk"], cfg["costs"], scfg["exits"]
    capital = float(cfg["account"]["demo_capital"])
    slip = costs["slippage_pct"] / 100
    fx = costs["fx_fee_pct"] / 100
    blackout = {pd.Timestamp(d) for d in cfg["calendar"].get("blackout_dates", [])}

    sigs = {t: compute_for(strat, df, scfg["signal"], cfg["universe"]) for t, df in frames.items()}
    tgt_mult = ex.get("target_atr_multiple")
    tradable = set(scfg["watchlist"])
    bench = cfg["backtest"]["benchmark"]
    dates = sigs[bench].index if bench in sigs else sorted(set().union(*[s.index for s in sigs.values()]))
    dates = [d for d in dates if d >= pd.Timestamp(start)]

    cash = capital
    positions: dict[str, Position] = {}
    pending: list[tuple[str, float, float, float]] = []  # ticker, signal close, atr, rank
    trades, equity_rows, kills = [], [], []
    prev_equity = capital
    losing_streak = 0
    pause_until = -1
    skipped_chase = skipped_slots = 0

    def close_pos(p: Position, d, px: float, reason: str):
        nonlocal cash, losing_streak
        fill = px * (1 - slip)
        value = fill * p.shares
        fee = value * fx
        cash += value - fee
        pnl = value - fee - (p.entry_px * p.shares + p.entry_fee)
        risk_cash = (p.entry_px - p.stop) * p.shares
        trades.append(
            dict(ticker=p.ticker, entry_date=p.entry_date.date(), exit_date=d.date(),
                 entry_px=round(p.entry_px, 4), exit_px=round(fill, 4), shares=round(p.shares, 4),
                 pnl=round(pnl, 2), ret_pct=round(100 * pnl / (p.entry_px * p.shares), 3),
                 r_multiple=round(pnl / risk_cash, 3) if risk_cash > 0 else np.nan,
                 days=p.days_held, reason=reason)
        )
        losing_streak = losing_streak + 1 if pnl < 0 else 0

    for i, d in enumerate(dates):
        # ---- 1. exits at the open / intraday
        for t in list(positions):
            bar = sigs[t].loc[d] if d in sigs[t].index else None
            if bar is None:
                continue
            p = positions[t]
            if p.exit_next_open:
                close_pos(p, d, bar.Open, p.exit_next_open); del positions[t]; continue
            if bar.Open <= p.stop:
                close_pos(p, d, bar.Open, "stop (gap)"); del positions[t]; continue
            if bar.Open >= p.target:
                close_pos(p, d, bar.Open, "target (gap)"); del positions[t]; continue
            if bar.Low <= p.stop:  # conservative: stop wins if both are touched
                close_pos(p, d, p.stop, "stop"); del positions[t]; continue
            if bar.High >= p.target:
                close_pos(p, d, p.target, "target"); del positions[t]; continue

        # ---- 2. entries at the open (signals from yesterday's close)
        equity_open = cash + sum(
            p.shares * (sigs[t].loc[d].Open if d in sigs[t].index else p.entry_px)
            for t, p in positions.items()
        )
        for t, sig_close, sig_atr, _rank in sorted(pending, key=lambda x: -x[3]):
            if t in positions or d not in sigs[t].index:
                continue
            if len(positions) >= risk["max_open_positions"]:
                skipped_slots += 1
                continue
            bar = sigs[t].loc[d]
            if bar.Open > sig_close * (1 + risk["max_chase_pct"] / 100):
                skipped_chase += 1
                continue
            entry = bar.Open * (1 + slip)
            stop = entry - ex["stop_atr_multiple"] * sig_atr
            target = entry + tgt_mult * sig_atr if tgt_mult else float("inf")
            if stop <= 0 or entry <= stop:
                continue
            shares = equity_open * risk["risk_per_trade_pct"] / 100 / (entry - stop)
            shares = min(shares, equity_open * risk["max_position_pct"] / 100 / entry)
            shares = min(shares, cash / (entry * (1 + fx)))
            if shares * entry < 1:
                continue
            fee = shares * entry * fx
            cash -= shares * entry + fee
            p = Position(t, d, entry, shares, stop, target, fee)
            positions[t] = p
            # same-day stop/target check on the entry bar
            if bar.Low <= stop:
                close_pos(p, d, stop, "stop"); del positions[t]
            elif bar.High >= target:
                close_pos(p, d, target, "target"); del positions[t]
        pending = []

        # ---- 3. end of day: sell signals, time stop, equity, new signals
        for t in list(positions):
            if d not in sigs[t].index:
                continue
            p = positions[t]
            bar = sigs[t].loc[d]
            p.days_held += 1
            if ex.get("exit_on_sell_signal", True) and bar.sell:
                p.exit_next_open = "sell signal"
            elif p.days_held >= ex["max_hold_days"]:
                close_pos(p, d, bar.Close, "time stop"); del positions[t]

        equity = cash + sum(
            p.shares * (sigs[t].loc[d].Close if d in sigs[t].index else p.entry_px)
            for t, p in positions.items()
        )
        equity_rows.append((d, equity))

        # kill switch: daily loss or losing streak -> no new entries for 5 days
        day_loss_pct = 100 * (prev_equity - equity) / prev_equity
        if day_loss_pct >= risk["daily_loss_limit_pct"]:
            kills.append((d.date(), f"daily loss {day_loss_pct:.1f}%"))
            pause_until = i + 5
        if losing_streak >= risk["max_losing_streak"]:
            kills.append((d.date(), f"{losing_streak} losses in a row"))
            pause_until = i + 5
            losing_streak = 0
        prev_equity = equity

        nxt = dates[i + 1] if i + 1 < len(dates) else None
        if i < pause_until or nxt is None or nxt in blackout:
            continue
        for t, s in sigs.items():
            if t in tradable and d in s.index and t not in positions:
                bar = s.loc[d]
                if bar.buy:
                    pending.append((t, bar.Close, bar.atr, bar["rank"]))

    # close anything still open at the last close (for stats only)
    last = dates[-1]
    for t in list(positions):
        close_pos(positions[t], last, sigs[t].loc[last].Close if last in sigs[t].index else positions[t].entry_px, "open at end")
        del positions[t]
    if equity_rows:
        equity_rows[-1] = (last, cash)

    eq = pd.Series({d: v for d, v in equity_rows}, name="equity")
    return Result(pd.DataFrame(trades), eq, kills, skipped_chase, skipped_slots)


def simulate_rotation(frames: dict[str, pd.DataFrame], cfg: dict, start: str) -> Result:
    """Trend Rotation: monthly top-N by momentum, only above the trend average."""
    scfg = cfg["strategies"]["trend"]
    sig, ex, costs = scfg["signal"], scfg["exits"], cfg["costs"]
    slip, fx = costs["slippage_pct"] / 100, costs["fx_fee_pct"] / 100
    stop_frac = ex["disaster_stop_pct"] / 100
    top_n = max(1, int(sig["top_n"]))
    watch = [t for t in scfg["watchlist"] if t in frames]

    closes = pd.DataFrame({t: frames[t]["Close"] for t in watch}).sort_index().ffill()
    mom = closes / closes.shift(int(sig["momentum_days"])) - 1
    sma = closes.rolling(int(sig["trend_sma"])).mean()
    eligible = (closes > sma) & (mom > 0)

    bench = cfg["backtest"]["benchmark"]
    dates = [d for d in frames[bench].index if d >= pd.Timestamp(start)]
    cash = float(cfg["account"]["demo_capital"])
    positions: dict[str, Position] = {}
    trades, equity_rows = [], []

    def bar(t, d):
        return frames[t].loc[d] if d in frames[t].index else None

    def close_pos(p: Position, d, px: float, reason: str):
        nonlocal cash
        fill = px * (1 - slip)
        value = fill * p.shares
        fee = value * fx
        cash += value - fee
        pnl = value - fee - (p.entry_px * p.shares + p.entry_fee)
        risk_cash = (p.entry_px - p.stop) * p.shares
        trades.append(dict(ticker=p.ticker, entry_date=p.entry_date.date(), exit_date=d.date(),
                           entry_px=round(p.entry_px, 4), exit_px=round(fill, 4), shares=round(p.shares, 4),
                           pnl=round(pnl, 2), ret_pct=round(100 * pnl / (p.entry_px * p.shares), 3),
                           r_multiple=round(pnl / risk_cash, 3) if risk_cash > 0 else np.nan,
                           days=p.days_held, reason=reason))

    prev = None
    for d in dates:
        # ---- monthly rebalance at the first open of a new month (signals from last close)
        if prev is not None and d.month != prev.month and prev in eligible.index:
            ranked = mom.loc[prev][eligible.loc[prev]].sort_values(ascending=False)
            target = list(ranked.index[:top_n])
            for t in list(positions):
                if t not in target:
                    b = bar(t, d)
                    if b is not None:
                        close_pos(positions[t], d, b.Open, "rotation")
                        del positions[t]
            equity_open = cash + sum(p.shares * (bar(t, d).Open if bar(t, d) is not None else p.entry_px)
                                     for t, p in positions.items())
            for t in target:
                b = bar(t, d)
                if t in positions or b is None:
                    continue
                entry = b.Open * (1 + slip)
                budget = min(equity_open / top_n, cash / (1 + fx))
                if budget < 1:
                    continue
                shares = budget / entry
                fee = shares * entry * fx
                cash -= shares * entry + fee
                positions[t] = Position(t, d, entry, shares, entry * (1 - stop_frac), float("inf"), fee)

        # ---- daily disaster stop
        for t in list(positions):
            b = bar(t, d)
            if b is None:
                continue
            p = positions[t]
            p.days_held += 1
            if b.Open <= p.stop:
                close_pos(p, d, b.Open, "stop (gap)"); del positions[t]
            elif b.Low <= p.stop:
                close_pos(p, d, p.stop, "stop"); del positions[t]

        equity = cash + sum(p.shares * (bar(t, d).Close if bar(t, d) is not None else p.entry_px)
                            for t, p in positions.items())
        equity_rows.append((d, equity))
        prev = d

    last = dates[-1]
    for t in list(positions):
        b = bar(t, last)
        close_pos(positions[t], last, b.Close if b is not None else positions[t].entry_px, "open at end")
        del positions[t]
    if equity_rows:
        equity_rows[-1] = (last, cash)
    eq = pd.Series({d: v for d, v in equity_rows}, name="equity")
    return Result(pd.DataFrame(trades), eq, [], 0, 0)


def run(frames: dict[str, pd.DataFrame], cfg: dict, start: str) -> Result:
    if cfg["strategy"] == "trend":
        return simulate_rotation(frames, cfg, start)
    return simulate(frames, cfg, start)


# ------------------------------------------------------------------- metrics
def max_drawdown(eq: pd.Series) -> float:
    return float(100 * (eq / eq.cummax() - 1).min()) if len(eq) else 0.0


def cagr(eq: pd.Series) -> float:
    if len(eq) < 2:
        return 0.0
    years = (eq.index[-1] - eq.index[0]).days / 365.25
    return float(100 * ((eq.iloc[-1] / eq.iloc[0]) ** (1 / years) - 1)) if years > 0 else 0.0


def last_12m(eq: pd.Series) -> float:
    if len(eq) < 2:
        return 0.0
    cut = eq.index[-1] - pd.DateOffset(years=1)
    base = eq[eq.index <= cut]
    base_val = base.iloc[-1] if len(base) else eq.iloc[0]
    return float(100 * (eq.iloc[-1] / base_val - 1))


def yearly(eq: pd.Series, bench: pd.Series) -> list:
    rows = []
    for y in sorted(set(eq.index.year)):
        e, b = eq[eq.index.year == y], bench[bench.index.year == y]
        pe, pb = eq[eq.index.year < y], bench[bench.index.year < y]
        e0 = pe.iloc[-1] if len(pe) else e.iloc[0]
        b0 = pb.iloc[-1] if len(pb) else b.iloc[0]
        rows.append((y, 100 * (e.iloc[-1] / e0 - 1), 100 * (b.iloc[-1] / b0 - 1)))
    return rows


def trade_stats(tr: pd.DataFrame) -> dict:
    if tr.empty:
        return dict(trades=0, win_rate=0.0, avg_win=0.0, avg_loss=0.0, pf=0.0, avg_r=0.0)
    wins, losses = tr[tr.pnl > 0], tr[tr.pnl <= 0]
    gross_loss = -losses.pnl.sum()
    return dict(
        trades=len(tr),
        win_rate=100 * len(wins) / len(tr),
        avg_win=wins.ret_pct.mean() if len(wins) else 0.0,
        avg_loss=losses.ret_pct.mean() if len(losses) else 0.0,
        pf=(wins.pnl.sum() / gross_loss) if gross_loss > 0 else float("inf"),
        avg_r=tr.r_multiple.mean(),
    )


def variant(cfg: dict, path: tuple, factor: float) -> tuple[dict, float]:
    c = copy.deepcopy(cfg)
    sect, key = path
    node = c["strategies"][c["strategy"]][sect]
    orig = node[key]
    val = orig * factor
    node[key] = max(1, int(round(val))) if isinstance(orig, int) else round(val, 2)
    return c, node[key]


# -------------------------------------------------------------------- report
def main() -> int:
    cfg = yaml.safe_load((ROOT / "config" / "desk_rules.yaml").read_text())
    uni = cfg["universe"]
    strat = cfg["strategy"]
    scfg = cfg["strategies"][strat]
    watchlist = scfg["watchlist"]
    clash = set(watchlist) & set(uni["pie_blocklist"])
    if clash:
        print(f"ERROR: watchlist contains pie tickers: {sorted(clash)}")
        return 1

    bt = cfg["backtest"]
    start = bt["start"]
    load_from = str(int(start[:4]) - 2) + start[4:]
    tickers = list(dict.fromkeys(watchlist + [bt["benchmark"]]))
    frames, missing = {}, []
    for t in tickers:
        try:
            frames[t] = desk_data.load(t, load_from)
            print(f"loaded {t}: {len(frames[t])} rows")
        except Exception as err:  # noqa: BLE001
            missing.append(t)
            print(f"WARNING {err}")
    if bt["benchmark"] not in frames:
        print("ERROR: benchmark data missing")
        return 1

    base = run(frames, cfg, start)
    st = trade_stats(base.trades)
    eq = base.equity
    dd, cg, l12 = max_drawdown(eq), cagr(eq), last_12m(eq)

    spy = frames[bt["benchmark"]]["Close"]
    spy = spy[spy.index >= pd.Timestamp(start)]
    spy_eq = spy / spy.iloc[0] * float(cfg["account"]["demo_capital"])

    shifts = cfg["backtest"]["go_criteria"]["robustness_shift_pct"] / 100
    rob_rows, rob_ok = [], True
    for path in scfg.get("robustness", []):
        for f in (1 - shifts, 1 + shifts):
            v, newval = variant(cfg, tuple(path), f)
            r = run(frames, v, start)
            s = trade_stats(r.trades)
            ok = s["pf"] > 1.0
            rob_ok &= ok
            rob_rows.append(f"| {path[1]} = {newval} | {s['trades']} | {s['pf']:.2f} | "
                            f"{cagr(r.equity):.1f}% | {max_drawdown(r.equity):.1f}% | {'pass' if ok else 'FAIL'} |")

    g = bt["go_criteria"]
    checks = [("Trades", f"{st['trades']}", f">= {g['min_trades']}", st["trades"] >= g["min_trades"])]
    if g.get("min_profit_factor") is not None:
        checks.append(("Profit factor", f"{st['pf']:.2f}", f"> {g['min_profit_factor']}", st["pf"] > g["min_profit_factor"]))
    if g.get("last_12m_positive"):
        checks.append(("Last 12 months", f"{l12:+.1f}%", "> 0%", l12 > 0))
    if g.get("max_drawdown_pct") is not None:
        checks.append(("Max drawdown", f"{dd:.1f}%", f"better than -{g['max_drawdown_pct']}%", dd > -g["max_drawdown_pct"]))
    checks.append(("Robustness (+-20%)", "see table", "all PF > 1.0", rob_ok))
    spy_cagr, spy_dd_v = cagr(spy_eq), max_drawdown(spy_eq)
    if g.get("max_cagr_gap_vs_benchmark") is not None:
        gap = spy_cagr - cg
        checks.append(("CAGR vs SPY", f"{cg:.1f}% vs {spy_cagr:.1f}%",
                       f"at most {g['max_cagr_gap_vs_benchmark']} pts below", gap <= g["max_cagr_gap_vs_benchmark"]))
    if g.get("max_dd_ratio_vs_benchmark") is not None:
        ratio = dd / spy_dd_v if spy_dd_v else 0.0
        checks.append(("Max drawdown vs SPY", f"{dd:.1f}% vs {spy_dd_v:.1f}%",
                       f"at most {int(100 * g['max_dd_ratio_vs_benchmark'])}% of SPY's", ratio <= g["max_dd_ratio_vs_benchmark"]))
    if g.get("beat_benchmark_risk_adjusted"):
        mar = cg / abs(dd) if dd else float("inf")
        spy_dd = max_drawdown(spy_eq)
        spy_mar = cagr(spy_eq) / abs(spy_dd) if spy_dd else float("inf")
        checks.append(("Return / max drawdown vs SPY", f"{mar:.2f} vs {spy_mar:.2f}", "higher than SPY", mar > spy_mar))
    go = all(c[3] for c in checks)

    REPORTS.mkdir(exist_ok=True)
    base.trades.to_csv(REPORTS / "trades.csv", index=False)
    eq.to_csv(REPORTS / "equity.csv", header=True)

    per_ticker = ""
    if not base.trades.empty:
        grp = base.trades.groupby("ticker").agg(trades=("pnl", "count"), pnl=("pnl", "sum"),
                                                win_rate=("pnl", lambda x: 100 * (x > 0).mean()))
        per_ticker = "\n".join(f"| {t} | {int(r.trades)} | {r.win_rate:.0f}% | {r.pnl:,.0f} |"
                               for t, r in grp.sort_values("pnl", ascending=False).iterrows())
    reasons = base.trades.reason.value_counts().to_dict() if not base.trades.empty else {}

    lines = [
        f"# Backtest report ({strat}, from {start[:4]}): {'GO' if go else 'NO-GO'}",
        "",
        f"Period {eq.index[0].date()} to {eq.index[-1].date()}, start capital "
        f"${cfg['account']['demo_capital']:,}, costs {cfg['costs']['fx_fee_pct']}% FX + "
        f"{cfg['costs']['slippage_pct']}% slippage per side.",
        f"Watchlist: {', '.join(t for t in watchlist if t in frames)}."
        + (f" Missing data: {', '.join(missing)}." if missing else ""),
        "",
        "## Verdict",
        "",
        "| Check | Result | Needed | Pass |",
        "| --- | --- | --- | --- |",
        *[f"| {a} | {b} | {c} | {'yes' if ok else 'NO'} |" for a, b, c, ok in checks],
        "",
        "## Desk vs. buying and holding SPY",
        "",
        "| | Desk | SPY buy & hold |",
        "| --- | --- | --- |",
        f"| CAGR | {cg:.1f}% | {cagr(spy_eq):.1f}% |",
        f"| Max drawdown | {dd:.1f}% | {max_drawdown(spy_eq):.1f}% |",
        f"| Last 12 months | {l12:+.1f}% | {last_12m(spy_eq):+.1f}% |",
        f"| Final value | ${eq.iloc[-1]:,.0f} | ${spy_eq.iloc[-1]:,.0f} |",
        "",
        "## Calendar years (Desk vs SPY)",
        "",
        "| Year | Desk | SPY |",
        "| --- | --- | --- |",
        *[f"| {y} | {dv:+.1f}% | {sv:+.1f}% |" for y, dv, sv in yearly(eq, spy_eq)],
        "",
        "## Trades",
        "",
        f"- Trades: {st['trades']}, win rate {st['win_rate']:.0f}%",
        f"- Average win {st['avg_win']:+.2f}%, average loss {st['avg_loss']:+.2f}%",
        f"- Average R multiple {st['avg_r']:+.2f}",
        f"- Exit reasons: {reasons}",
        f"- Signals skipped: {base.skipped_chase} (price ran >{cfg['risk']['max_chase_pct']}%), "
        f"{base.skipped_slots} (all {cfg['risk']['max_open_positions']} slots full)",
        f"- Kill-switch pauses: {len(base.kill_events)}",
        "",
        "| Ticker | Trades | Win rate | P&L ($) |",
        "| --- | --- | --- | --- |",
        per_ticker,
        "",
        "## Robustness (each setting shifted -20% and +20%, rounded)",
        "",
        "| Variant | Trades | PF | CAGR | Max DD | |",
        "| --- | --- | --- | --- | --- | --- |",
        *rob_rows,
        "",
        "## Not simulated",
        "",
        "- Earnings and Fed/CPI blackouts (the live bot applies them; history is not reliable enough here).",
        "- Kill switch is simulated as a 5-day pause; live it stops the bot until you restart it.",
        "- Survivorship: today's watchlist is tested on the past.",
    ]
    report = "\n".join(lines)
    (REPORTS / "backtest_report.md").write_text(report)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a") as fh:
            fh.write(report)
    print(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
