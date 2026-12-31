#!/usr/bin/env python3
"""Collect CS2 price snapshots from public marketplace APIs.

Sources (no accounts, no API keys, no Steam automation):
  - DMarket aggregated prices: POST /marketplace-api/v1/aggregated-prices
  - Waxpeer prices: GET /v1/prices?game=csgo&minified=0

One snapshot per 30-minute slot (slot = epoch // 1800). Idempotent: if a
market already succeeded for the slot, it is not fetched again unless --force.
A failure on one market does not skip the other.

Writes SQLite (db/skins.sqlite), an append-only JSONL log (logs/collector.jsonl),
and a gzip copy of each successful response (snapshots/<slot>_<market>.json.gz).
"""
from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import gzip
import json
import os
import sqlite3
import sys
import time
import unicodedata
import urllib.error
import urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE, "db", "skins.sqlite")
SNAP = os.path.join(BASE, "snapshots")
LOG = os.path.join(BASE, "logs", "collector.jsonl")
LOCK = os.path.join(BASE, "db", "collector.lock")
SLOT_SEC = 1800

# Waxpeer public API, no key. One request returns the CS2 catalog.
# Integer prices: 1000 = 1 USD. Docs: https://docs.waxpeer.com/api/buy-items/prices
# Without include_hold, items with a trade lock are excluded.
WAXPEER_URL = "https://api.waxpeer.com/v1/prices?game=csgo&minified=0"
WAXPEER_MIN_GAP = 300

# DMarket public aggregated prices. No signature required for this endpoint.
DMARKET_URL = "https://api.dmarket.com/marketplace-api/v1/aggregated-prices"
UA = "cs2-paper-trading/1.0 (paper validation; public APIs only)"


def now_utc() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def iso(t: dt.datetime) -> str:
    return t.astimezone(dt.timezone.utc).isoformat(timespec="seconds")


def log(event: str, **kw) -> None:
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    rec = {"ts_utc": iso(now_utc()), "event": event}
    rec.update(kw)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def norm_name(s: str) -> str:
    return unicodedata.normalize("NFC", " ".join(str(s).split()))


def db() -> sqlite3.Connection:
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    con = sqlite3.connect(DB, timeout=30)
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript(
        """
    CREATE TABLE IF NOT EXISTS snapshots (
        slot INTEGER NOT NULL, market TEXT NOT NULL,
        slot_utc TEXT NOT NULL,
        fetched_at_utc TEXT NOT NULL, status TEXT NOT NULL,
        http_code INTEGER, n_items INTEGER, n_priced INTEGER, note TEXT,
        PRIMARY KEY (slot, market));
    CREATE TABLE IF NOT EXISTS prices (
        slot INTEGER NOT NULL, market TEXT NOT NULL, market_hash_name TEXT NOT NULL,
        ask REAL, bid REAL, ask_count INTEGER, bid_count INTEGER,
        median REAL, suggested REAL, currency TEXT,
        PRIMARY KEY (slot, market, market_hash_name));
    CREATE INDEX IF NOT EXISTS ix_prices_name ON prices (market, market_hash_name, slot);
    CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
    """
    )
    return con


def http(method: str, url: str, payload: dict | None = None, timeout: int = 90):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("User-Agent", UA)
    req.add_header("Accept", "application/json")
    if payload is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.getcode(), resp.read(), ""
    except urllib.error.HTTPError as e:
        body = e.read() if e.fp else b""
        return e.code, body, str(e)
    except Exception as e:
        return 0, b"", f"{type(e).__name__}: {e}"


def save_raw(slot: int, market: str, body: bytes) -> str:
    os.makedirs(SNAP, exist_ok=True)
    path = os.path.join(SNAP, f"{slot}_{market}.json.gz")
    with gzip.open(path, "wb") as f:
        f.write(body)
    return path


def _cnt(x) -> int:
    try:
        return int(x) if x not in (None, "") else 0
    except Exception:
        return 0


def _amt(x):
    try:
        return int(x.get("Amount")) / 100.0 if x and x.get("Amount") not in (None, "") else None
    except Exception:
        return None


def fetch_waxpeer(con: sqlite3.Connection, slot: int) -> dict:
    last = con.execute("SELECT v FROM meta WHERE k='waxpeer_last_call'").fetchone()
    if last:
        gap = time.time() - float(last[0])
        if gap < WAXPEER_MIN_GAP:
            return {
                "status": "skipped_rate_limit",
                "http": None,
                "rows": [],
                "note": f"last call {gap:.0f}s ago (<{WAXPEER_MIN_GAP}s)",
            }
    con.execute("INSERT OR REPLACE INTO meta VALUES ('waxpeer_last_call', ?)", (str(time.time()),))
    con.commit()
    code, body, err = http("GET", WAXPEER_URL)
    if code != 200:
        note = err or (
            f"HTTP {code}: HTML response, not JSON"
            if body[:1] == b"<"
            else body[:200].decode("utf-8", "replace")
        )
        return {"status": "error", "http": code, "rows": [], "note": note[:300]}
    try:
        data = json.loads(body)
        if not isinstance(data, dict) or not data.get("success") or not isinstance(data.get("items"), list):
            raise ValueError("Waxpeer response missing success/items")
        rows, seen = [], set()
        for it in data["items"]:
            name = norm_name(it.get("name") or "")
            if not name or name in seen:
                continue
            seen.add(name)
            try:
                price = float(it["min"]) / 1000.0 if it.get("min") is not None else None
                if price is not None and not (0 < price < float("inf")):
                    price = None
            except (TypeError, ValueError):
                price = None
            rows.append(
                (slot, "waxpeer", name, price, None, _cnt(it.get("count")), None, None, None, "USD")
            )
        if not rows:
            raise ValueError("empty Waxpeer response")
    except Exception as e:
        return {"status": "error", "http": code, "rows": [], "note": f"invalid response: {e}"[:300]}
    save_raw(slot, "waxpeer", body)
    return {"status": "ok", "http": code, "rows": rows, "note": "1 request"}


def fetch_dmarket(slot: int) -> dict:
    items, cursor, pages, raw_pages = [], None, 0, []
    d: dict = {}
    while True:
        payload = {"filter": {"game": "a8db"}, "limit": "1000"}
        if cursor:
            payload["cursor"] = cursor
        code, body, err = 0, b"", ""
        invalid = None
        for attempt in range(4):
            code, body, err = http("POST", DMARKET_URL, payload)
            invalid = None
            if code == 200:
                try:
                    d = json.loads(body)
                    if not isinstance(d, dict):
                        raise ValueError("DMarket response is not a JSON object")
                    break
                except (ValueError, UnicodeDecodeError) as e:
                    invalid = f"invalid DMarket response: {e}"
            retryable = invalid is not None or code in (429, 0) or code >= 500
            if not retryable:
                break
            if attempt < 3:
                time.sleep(2 * (attempt + 1))
        if invalid is not None:
            return {"status": "error", "http": code, "rows": [], "note": invalid[:300]}
        if code != 200:
            return {
                "status": "error",
                "http": code,
                "rows": [],
                "note": (err or body[:200].decode("utf-8", "replace"))[:300],
            }
        page = d.get("aggregatedPrices") or []
        raw_pages.append(d)
        items.extend(page)
        pages += 1
        cursor = d.get("nextCursor")
        if not cursor or not page or pages > 80:
            break
        time.sleep(0.25)  # observed limit: 12 req/s
    save_raw(slot, "dmarket", json.dumps(raw_pages).encode("utf-8"))
    rows, seen = [], set()
    for it in items:
        name = norm_name(it.get("title") or "")
        if not name or name in seen:
            continue
        seen.add(name)
        rows.append(
            (
                slot,
                "dmarket",
                name,
                _amt(it.get("offerBestPrice")),
                _amt(it.get("orderBestPrice")),
                _cnt(it.get("offerCount")),
                _cnt(it.get("orderCount")),
                None,
                None,
                "USD",
            )
        )
    return {"status": "ok", "http": 200, "rows": rows, "note": f"{pages} pages"}


def record(con: sqlite3.Connection, slot: int, market: str, res: dict) -> None:
    t = dt.datetime.fromtimestamp(slot * SLOT_SEC, dt.timezone.utc)
    priced = sum(1 for r in res["rows"] if r[3] is not None)
    with con:
        if res["status"] == "ok":
            con.execute("DELETE FROM prices WHERE slot=? AND market=?", (slot, market))
            con.executemany("INSERT OR REPLACE INTO prices VALUES (?,?,?,?,?,?,?,?,?,?)", res["rows"])
        con.execute(
            "INSERT OR REPLACE INTO snapshots VALUES (?,?,?,?,?,?,?,?,?)",
            (
                slot,
                market,
                iso(t),
                iso(now_utc()),
                res["status"],
                res["http"],
                len(res["rows"]),
                priced,
                res["note"],
            ),
        )
    log(
        "snapshot",
        slot=slot,
        slot_utc=iso(t),
        market=market,
        status=res["status"],
        http=res["http"],
        items=len(res["rows"]),
        priced=priced,
        note=res["note"],
    )


def main() -> int:
    ap = argparse.ArgumentParser(description="Collect CS2 price snapshots (paper trading)")
    ap.add_argument("--force", action="store_true", help="refetch even if the slot is already complete")
    ap.add_argument("--slot", type=int, default=None)
    a = ap.parse_args()
    os.makedirs(SNAP, exist_ok=True)
    os.makedirs(os.path.dirname(LOCK), exist_ok=True)
    lockf = open(LOCK, "w")
    try:
        fcntl.flock(lockf, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        log("skipped", reason="another collector instance is running")
        print("another collector instance is running")
        return 0
    slot = a.slot if a.slot is not None else int(time.time() // SLOT_SEC)
    con = db()
    done = {m: s for m, s in con.execute("SELECT market, status FROM snapshots WHERE slot=?", (slot,))}
    summary = {}
    for market in ("dmarket", "waxpeer"):
        if done.get(market) == "ok" and not a.force:
            summary[market] = "already_ok"
            continue
        try:
            res = fetch_waxpeer(con, slot) if market == "waxpeer" else fetch_dmarket(slot)
        except Exception as e:
            # A failure on one market must not block the other.
            res = {
                "status": "error",
                "http": None,
                "rows": [],
                "note": f"{type(e).__name__}: {e}"[:300],
            }
        if res["status"] == "skipped_rate_limit":
            log("skipped", slot=slot, market=market, reason=res["note"])
        else:
            record(con, slot, market, res)
        summary[market] = f"{res['status']} ({len(res['rows'])} items)"
    print(json.dumps({"slot": slot, **summary}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
