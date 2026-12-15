"""Minimal Trading 212 Public API client (equity endpoints only).

Docs: https://docs.trading212.com  -  auth is HTTP Basic with API key + secret.
This client refuses to talk to the live environment: the desk is demo-only
until Phase 7 is built and approved.
"""
from __future__ import annotations

import base64
import time

import requests

BASE = {"demo": "https://demo.trading212.com/api/v0"}


class T212Error(RuntimeError):
    pass


class T212:
    def __init__(self, key: str, secret: str, env: str = "demo"):
        if env not in BASE:
            raise T212Error(f"Environment {env!r} is not allowed. This bot is demo-only.")
        token = base64.b64encode(f"{key}:{secret}".encode()).decode()
        self.base = BASE[env]
        self.s = requests.Session()
        self.s.headers.update({"Authorization": f"Basic {token}", "Content-Type": "application/json"})

    # ------------------------------------------------------------ plumbing --
    def _req(self, method: str, path: str, json=None, params=None, retries: int = 4):
        for attempt in range(retries):
            r = self.s.request(method, self.base + path, json=json, params=params, timeout=30)
            if r.status_code == 429:  # rate limited: wait and retry
                wait = float(r.headers.get("x-ratelimit-reset-in", 0) or 0) or 5 * (attempt + 1)
                time.sleep(min(wait, 60))
                continue
            if r.status_code >= 400:
                raise T212Error(f"{method} {path} -> {r.status_code}: {r.text[:300]}")
            return r.json() if r.text else None
        raise T212Error(f"{method} {path}: still rate limited after {retries} tries")

    # ---------------------------------------------------------------- reads --
    def summary(self) -> dict:
        return self._req("GET", "/equity/account/summary")

    def positions(self) -> list[dict]:
        time.sleep(1.1)  # 1 request / second
        return self._req("GET", "/equity/positions") or []

    def instruments(self) -> list[dict]:
        return self._req("GET", "/equity/metadata/instruments") or []

    def pending_orders(self) -> list[dict]:
        return self._req("GET", "/equity/orders") or []

    def order(self, order_id) -> dict:
        time.sleep(1.1)
        return self._req("GET", f"/equity/orders/{order_id}")

    # --------------------------------------------------------------- writes --
    def market(self, ticker: str, quantity: float) -> dict:
        """Positive quantity buys, negative sells."""
        return self._req("POST", "/equity/orders/market",
                         json={"ticker": ticker, "quantity": quantity, "extendedHours": False})

    def stop(self, ticker: str, quantity: float, stop_price: float) -> dict:
        """Negative quantity = sell stop. Good till cancelled."""
        return self._req("POST", "/equity/orders/stop",
                         json={"ticker": ticker, "quantity": quantity,
                               "stopPrice": stop_price, "timeValidity": "GOOD_TILL_CANCEL"})

    def cancel(self, order_id) -> None:
        self._req("DELETE", f"/equity/orders/{order_id}")
