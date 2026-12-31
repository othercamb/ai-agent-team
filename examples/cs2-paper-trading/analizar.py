#!/usr/bin/env python3
"""Paper analysis of CS2 spreads between Waxpeer and DMarket.

For each snapshot (30-minute slot) and each item priced on both markets:
  A) buy on Waxpeer at the lowest listed price (ask) and sell on DMarket.
     - 'listed': sell at DMarket's lowest listed price (optimistic: someone must buy your listing)
     - 'instant': sell into DMarket's best buy order (conservative)
  B) buy on DMarket at the lowest listed price and sell on Waxpeer at the lowest listed price
     (Waxpeer does not publish buy orders in the collected feed, so only the 'listed' scenario exists).

Net = sell_price * (1 - seller_fee_on_the_sell_market) - buy_price.

Fee assumptions, checked 28 Dec 2026:
  - DMarket CS2 sell fee 2% (can rise toward 10% on illiquid skins):
    https://support.dmarket.com/hc/en-us/articles/25141430592401-DMarket-Fees
  - Waxpeer sell fee 6% without the mobile app connected (2% with the app):
    https://waxpeer.com/faq/fees-sell
    This script uses 6%, the conservative case.

Evaluation: each paper buy is reviewed 7 days later (CS2 trade-hold window)
using the first available snapshot between +7 days and +7 days + tolerance,
at the sell price observed at that later snapshot.

This is simulation only. No capital is used, no orders are placed, and Steam is not automated.
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import sqlite3
import statistics

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE, "db", "skins.sqlite")
REP = os.path.join(BASE, "reports")
SLOT_SEC = 1800
FEE = {"dmarket": 0.02, "waxpeer": 0.06}
FEE_INFO = {
    "dmarket": "2% base on CS2, up to 10% if illiquid; https://support.dmarket.com/hc/en-us/articles/25141430592401-DMarket-Fees; checked 2026-12-28",
    "waxpeer": "6% without the mobile app connected (2% with the app); https://waxpeer.com/faq/fees-sell; checked 2026-12-28",
}
MARKETS = ("dmarket", "waxpeer")
OTHER = "waxpeer"
LABEL = {"dmarket": "DMarket", "waxpeer": "Waxpeer"}
HOLD = dt.timedelta(days=7)


def md_cell(value) -> str:
    """Escape pipes so item names do not break Markdown tables."""
    return str(value).replace("|", "\\|")


def slot_utc(slot: int) -> dt.datetime:
    return dt.datetime.fromtimestamp(slot * SLOT_SEC, dt.timezone.utc)


def load(con: sqlite3.Connection):
    snaps = {}
    for slot, market, status, n in con.execute("SELECT slot, market, status, n_items FROM snapshots"):
        snaps.setdefault(slot, {})[market] = (status, n)
    prices = {}
    for slot, market, name, ask, bid, ac, bc, med in con.execute(
        "SELECT slot, market, market_hash_name, ask, bid, ask_count, bid_count, median FROM prices"
    ):
        prices.setdefault(slot, {}).setdefault(market, {})[name] = dict(
            ask=ask, bid=bid, ac=ac or 0, bc=bc or 0, med=med
        )
    return snaps, prices


def pair_candidates(slot, prices, a):
    sp = prices.get(slot, {}).get(OTHER, {})
    dm = prices.get(slot, {}).get("dmarket", {})
    out = []
    min_qty = a.min_waxpeer_qty
    for name in sp.keys() & dm.keys():
        s, d = sp[name], dm[name]
        if (s["ac"] < min_qty) or (d["ac"] < a.min_dmarket_offers):
            continue
        # A: buy on Waxpeer, sell on DMarket
        if s["ask"] and s["ask"] >= a.min_price and d["ask"]:
            for scen, sell in (("listed", d["ask"]), ("instant", d["bid"])):
                if not sell:
                    continue
                net = sell * (1 - FEE["dmarket"]) - s["ask"]
                out.append(
                    dict(
                        slot=slot,
                        name=name,
                        direction=f"{OTHER}->dmarket",
                        scenario=scen,
                        buy=s["ask"],
                        sell=sell,
                        gross=sell - s["ask"],
                        net=net,
                        ret=net / s["ask"],
                        liq_buy=s["ac"],
                        liq_sell=d["ac"],
                    )
                )
        # B: buy on DMarket, sell on Waxpeer
        if d["ask"] and d["ask"] >= a.min_price and s["ask"] and d["bc"] >= a.min_dmarket_orders:
            sell = s["ask"]
            net = sell * (1 - FEE[OTHER]) - d["ask"]
            out.append(
                dict(
                    slot=slot,
                    name=name,
                    direction=f"dmarket->{OTHER}",
                    scenario="listed",
                    buy=d["ask"],
                    sell=sell,
                    gross=sell - d["ask"],
                    net=net,
                    ret=net / d["ask"],
                    liq_buy=d["ac"],
                    liq_sell=s["ac"],
                )
            )
    return out


def raw_spreads(slot, prices):
    """Largest gross gaps (no fees). Observation only; not net opportunities."""
    sp = prices.get(slot, {}).get(OTHER, {})
    dm = prices.get(slot, {}).get("dmarket", {})
    rows = []
    for name in sp.keys() & dm.keys():
        s, d = sp[name], dm[name]
        if s["ask"] and d["ask"]:
            rows.append(
                (
                    name,
                    s["ask"],
                    d["ask"],
                    d["bid"],
                    (d["ask"] - s["ask"]) / s["ask"],
                    (s["ask"] - d["ask"]) / d["ask"],
                )
            )
    return rows


def sell_price_at(prices, slot, name, direction, scenario):
    venue = direction.split("->", 1)[1]
    d = prices.get(slot, {}).get(venue, {}).get(name)
    if not d:
        return None
    return d["ask"] if scenario == "listed" else d["bid"]


def selection_reason(x, prices, a):
    """None if the candidate may open a paper buy; otherwise the discard reason."""
    if not (x["net"] > 0 and x["ret"] * 100 >= a.min_net_pct):
        return "no_edge"
    if x["ret"] * 100 > a.max_net_pct + 1e-9:
        return "outlier"
    if x["buy"] > a.max_buy + 1e-9:
        return "buy_cap"
    src, dest = x["direction"].split("->", 1)
    m = prices.get(x["slot"], {})
    minimum = {"waxpeer": a.min_waxpeer_qty, "dmarket": a.min_dmarket_offers}
    for venue in (src, dest):
        p = m.get(venue, {}).get(x["name"])
        if not p or p["ac"] < minimum[venue]:
            return "liquidity"
    d = m[dest][x["name"]]
    bid = d["bid"] if d["bid"] and d["bid"] > 0 and d["bc"] >= 1 else None
    if x["scenario"] == "instant":
        return None if bid is not None else "liquidity"
    if bid is not None:
        ref = bid
    else:
        # Waxpeer does not publish buy orders in the collected feed:
        # use the median listed price of the item across markets in this snapshot.
        asks = [
            v[x["name"]]["ask"]
            for v in m.values()
            if x["name"] in v and v[x["name"]]["ask"] and v[x["name"]]["ask"] > 0
        ]
        if len(asks) < 2:
            return "no_reference"
        ref = statistics.median(asks)
    if x["sell"] > ref * (1 + a.max_premium_pct / 100.0) + 1e-9:
        return "listed_too_high"
    return None


def main() -> None:
    ap = argparse.ArgumentParser(description="CS2 paper-trading analysis")
    ap.add_argument("--budget", type=float, default=500.0, help="fictional total budget for open paper buys (USD)")
    ap.add_argument("--min-waxpeer-qty", type=int, default=3)
    ap.add_argument("--min-dmarket-offers", type=int, default=5)
    ap.add_argument("--min-dmarket-orders", type=int, default=0)
    ap.add_argument("--min-price", type=float, default=1.0, help="minimum buy price (USD)")
    ap.add_argument("--min-net-pct", type=float, default=0.0, help="minimum net return to open a paper buy (%%)")
    ap.add_argument("--max-per-slot", type=int, default=0, help="cap on paper buys per snapshot; 0 = no extra cap")
    ap.add_argument("--max-buy", type=float, default=50.0, help="maximum price per paper buy (USD)")
    ap.add_argument("--max-net-pct", type=float, default=50.0, help="discard expected net returns above this %%")
    ap.add_argument("--max-premium-pct", type=float, default=15.0, help="max listing premium over the reference (%%)")
    ap.add_argument("--tolerance-hours", type=float, default=6.0)
    ap.add_argument("--report", default=None)
    a = ap.parse_args()

    if not os.path.exists(DB):
        raise SystemExit(f"database not found: {DB}\nRun recolector.py first.")

    con = sqlite3.connect(DB)
    con.executescript(
        """
    CREATE TABLE IF NOT EXISTS paper_trades (
        slot INTEGER, market_hash_name TEXT, direction TEXT, scenario TEXT,
        buy REAL, sell_at_entry REAL, net_at_entry REAL, ret_at_entry REAL,
        status TEXT, eval_slot INTEGER, sell_at_exit REAL, net_exit REAL, ret_exit REAL,
        PRIMARY KEY (slot, market_hash_name, direction, scenario));
    """
    )
    cols = {r[1] for r in con.execute("PRAGMA table_info(paper_trades)")}
    if "invalid_reason" not in cols:
        con.execute("ALTER TABLE paper_trades ADD COLUMN invalid_reason TEXT")
    con.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS paper_selection_slots (slot INTEGER PRIMARY KEY, rule TEXT NOT NULL)")
    migration = "paper_selection_v2"
    if not con.execute("SELECT 1 FROM meta WHERE k=?", (migration,)).fetchone():
        con.execute(
            "UPDATE paper_trades SET status='invalid', invalid_reason=? WHERE status='open'",
            ("Previous rule: selected by highest return without filtering atypical listings",),
        )
        con.execute(
            "INSERT INTO meta VALUES (?, ?)",
            (migration, dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")),
        )
    con.commit()

    snaps, prices = load(con)
    slots = sorted(snaps)

    def ok(s, m):
        return snaps[s].get(m, ("",))[0] == "ok"

    both_ok = [s for s in slots if ok(s, OTHER) and ok(s, "dmarket")]
    comparable = set(both_ok)
    processed = {r[0] for r in con.execute("SELECT slot FROM paper_selection_slots")}
    tol_slots = int(a.tolerance_hours * 3600 / SLOT_SEC)
    hold_slots = int(HOLD.total_seconds() / SLOT_SEC)

    # Chronological pass: first evaluate paper buys that have reached 7 days, then open new ones.
    # Each comparable slot is processed once, so rerunning analysis does not duplicate buys.
    opened = 0
    for s in slots:
        for slot, name, direction, scenario, buy in con.execute(
            "SELECT slot, market_hash_name, direction, scenario, buy FROM paper_trades WHERE status='open' AND slot < ?",
            (s,),
        ).fetchall():
            target = slot + hold_slots
            key = (slot, name, direction, scenario)
            if target <= s <= target + tol_slots:
                p = sell_price_at(prices, s, name, direction, scenario)
                if p:
                    venue = direction.split("->", 1)[1]
                    net = p * (1 - FEE[venue]) - buy
                    con.execute(
                        "UPDATE paper_trades SET status='closed', eval_slot=?, sell_at_exit=?, net_exit=?, ret_exit=? "
                        "WHERE slot=? AND market_hash_name=? AND direction=? AND scenario=?",
                        (s, p, net, net / buy, *key),
                    )
            elif s > target + tol_slots:
                con.execute(
                    "UPDATE paper_trades SET status='no_data' "
                    "WHERE slot=? AND market_hash_name=? AND direction=? AND scenario=?",
                    key,
                )

        if s not in comparable or s in processed:
            continue
        c = [x for x in pair_candidates(s, prices, a) if selection_reason(x, prices, a) is None]
        # Among valid candidates, highest return first; ties prefer an instant sale.
        c.sort(key=lambda x: (-x["ret"], 0 if x["scenario"] == "instant" else 1, x["name"], x["direction"]))
        active = con.execute("SELECT market_hash_name, buy FROM paper_trades WHERE status='open'").fetchall()
        used = {r[0] for r in active}
        budget = a.budget - sum(r[1] for r in active)
        k = 0
        for x in c:
            if a.max_per_slot and k >= a.max_per_slot:
                break
            if x["name"] in used or x["buy"] > budget + 1e-9:
                continue
            cur = con.execute(
                "INSERT OR IGNORE INTO paper_trades "
                "(slot, market_hash_name, direction, scenario, buy, sell_at_entry, net_at_entry, ret_at_entry, status) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (s, x["name"], x["direction"], x["scenario"], x["buy"], x["sell"], x["net"], x["ret"], "open"),
            )
            if cur.rowcount:
                used.add(x["name"])
                budget -= x["buy"]
                k += 1
                opened += 1
        con.execute("INSERT INTO paper_selection_slots VALUES (?, ?)", (s, migration))
    con.commit()

    now = dt.datetime.now(dt.timezone.utc)
    L = []
    L.append(f"# Paper validation report: CS2 skins Waxpeer vs DMarket ({now:%Y-%m-%d})\n")
    L.append(f"Generated: {now:%Y-%m-%d %H:%M} UTC. Simulation only: no capital, no accounts, no live trading.\n")
    L.append("## Snapshot coverage\n")
    L.append("| Slot (UTC) | " + " | ".join(LABEL[m] for m in MARKETS) + " |\n|---|---|---|")
    for s in slots:

        def cell(m):
            st = snaps[s].get(m)
            return "no data" if not st else f"{st[0]} ({st[1]} items)"

        L.append(f"| {slot_utc(s):%Y-%m-%d %H:%M} | " + " | ".join(cell(m) for m in MARKETS) + " |")
    L.append("")
    counts = {m: sum(1 for s in slots if ok(s, m)) for m in MARKETS}
    L.append(
        f"Snapshots: {len(slots)} slot{'s' if len(slots) != 1 else ''}; "
        + "; ".join(f"{LABEL[m]} ok: {counts[m]}" for m in MARKETS)
        + f"; Waxpeer and DMarket ok: {len(both_ok)}.\n"
    )
    for m in MARKETS:
        if slots and counts[m] == 0:
            notes = [r[0] for r in con.execute("SELECT DISTINCT note FROM snapshots WHERE market=? AND status!='ok'", (m,))]
            L.append(
                f"**Gap:** no successful {LABEL[m]} snapshot. Recorded reason: "
                + "; ".join(n or "" for n in notes)
                + ".\n"
            )

    L.append("## Parameters\n")
    L.append(
        f"- Fictional total budget: USD {a.budget:.0f} across all open paper buys; "
        f"maximum USD {a.max_buy:.0f} per buy (one unit); at most 1 open buy per item."
    )
    L.append(
        f"- Open rule: instant sale into the best buy order, or a listed sale at no more than "
        f"{a.max_premium_pct:.0f}% above the destination market's best buy order. "
        f"If that market does not publish buy orders, the reference is the median listed price across markets."
    )
    L.append(
        f"- Expected net returns above {a.max_net_pct:.0f}% are discarded as outliers. "
        "Instant sales and using a buy order as reference require at least 1 buy order."
    )
    if a.max_per_slot:
        L.append(f"- Extra cap: {a.max_per_slot} paper buys per snapshot.")
    L.append(
        f"- Minimum liquidity: Waxpeer quantity >= {a.min_waxpeer_qty}; "
        f"DMarket offers >= {a.min_dmarket_offers}; DMarket buy orders >= {a.min_dmarket_orders}."
    )
    L.append(f"- Minimum buy price: USD {a.min_price:.2f}; minimum net return to open: {a.min_net_pct:.1f}%.")
    L.append("- Seller fees:")
    for m in MARKETS:
        L.append(f"  - {LABEL[m]}: {FEE_INFO[m]}")
    L.append(
        "- Net subtracts only the seller fee. It does not include deposits, withdrawals, or FX, "
        "and it does not guarantee that the item sells at the listed price.\n"
    )

    L.append("## Net opportunities in the latest comparable snapshot\n")
    if both_ok:
        s = both_ok[-1]
        c = sorted(pair_candidates(s, prices, a), key=lambda x: -x["ret"])
        pos = [x for x in c if x["net"] > 0]
        common = sum(
            1
            for n in prices[s].get(OTHER, {}).keys() & prices[s].get("dmarket", {}).keys()
            if prices[s][OTHER][n]["ask"] and prices[s]["dmarket"][n]["ask"]
        )
        L.append("### Waxpeer vs DMarket\n")
        L.append(
            f"Snapshot {slot_utc(s):%Y-%m-%d %H:%M} UTC: {common} items priced on both markets; "
            f"{len(c)} combinations after filters; {len(pos)} with positive net.\n"
        )
        for direction in (f"{OTHER}->dmarket", f"dmarket->{OTHER}"):
            for scen in ("listed", "instant"):
                sub = [x for x in c if x["direction"] == direction and x["scenario"] == scen]
                if sub:
                    L.append(
                        f"- {direction}, {scen}: {len(sub)} combinations; "
                        f"{sum(1 for x in sub if x['net'] > 0)} with positive net."
                    )
        L.append("")
        eligible = [x for x in c if selection_reason(x, prices, a) is None]
        L.append(
            f"Meet the open rule: {len(eligible)} combinations. "
            "The next table shows only those combinations.\n"
        )
        L.append("| Item | Direction | Scenario | Buy | Sell | Net USD | Net % |\n|---|---|---|---:|---:|---:|---:|")
        for x in eligible[:20]:
            L.append(
                f"| {md_cell(x['name'])} | {x['direction']} | {x['scenario']} | {x['buy']:.2f} | {x['sell']:.2f} | {x['net']:.2f} | {x['ret']*100:.1f} |"
            )
        L.append("")
        L.append(
            "**Note:** without these filters, the highest returns can be listings far above the market. "
            "Paper buys apply the filters in Parameters. "
            "The next table uses only DMarket's best buy order (instant sale), a more conservative scenario. "
            "All of this is observation, not realized profit."
        )
        L.append("")
        L.append("| Item | Direction | Buy | DMarket best bid | Net USD | Net % | DMarket orders |")
        L.append("|---|---|---:|---:|---:|---:|---:|")
        inst = [x for x in c if x["scenario"] == "instant"]
        for x in inst[:10]:
            orders = prices[s]["dmarket"][x["name"]]["bc"]
            L.append(
                f"| {md_cell(x['name'])} | {x['direction']} | {x['buy']:.2f} | {x['sell']:.2f} | {x['net']:.2f} | {x['ret']*100:.1f} | {orders} |"
            )
        L.append("")
        raw = raw_spreads(s, prices)
        if raw:
            L.append("### Gross gaps observed without filters: Waxpeer vs DMarket (no fees)\n")
            L.append(
                "| Item | Waxpeer min | DMarket min listed | DMarket best bid | Gross Waxpeer->DM % | Gross DM->Waxpeer % |\n|---|---:|---:|---:|---:|---:|"
            )
            for r in sorted(raw, key=lambda r: -max(r[4], r[5]))[:15]:
                bid = "" if r[3] is None else f"{r[3]:.2f}"
                L.append(f"| {md_cell(r[0])} | {r[1]:.2f} | {r[2]:.2f} | {bid} | {r[4]*100:.1f} | {r[5]*100:.1f} |")
            L.append("")
    else:
        L.append("No snapshot yet has both markets, so cross-market spreads cannot be computed.\n")
        dm_slots = [s for s in slots if ok(s, "dmarket")]
        if dm_slots:
            s = dm_slots[-1]
            dm = prices[s]["dmarket"]
            rows = []
            for name, d in dm.items():
                if d["ask"] and d["bid"] and d["ask"] >= a.min_price and d["ac"] >= a.min_dmarket_offers:
                    rows.append((name, d["ask"], d["bid"], d["ac"], d["bc"], d["bid"] * (1 - FEE["dmarket"]) / d["ask"] - 1))
            rows.sort(key=lambda r: -r[5])
            L.append(f"### DMarket internal reference (snapshot {slot_utc(s):%Y-%m-%d %H:%M} UTC)\n")
            L.append(
                "This is not cross-market arbitrage: it shows the gap between the best buy order and the lowest listed price "
                "inside DMarket, net of 2%. It is a liquidity and dispersion check.\n"
            )
            L.append(f"Items with ask and bid that pass filters: {len(rows)}.\n")
            crossed = sum(1 for x in rows if x[2] > x[1])
            L.append(
                f"Note: on {crossed} of these items the best buy order sits above the lowest listed price. "
                "That can come from attribute-specific orders (float, phase, pattern) or stale aggregate data; they are not treated as opportunities.\n"
            )
            L.append("| Item | Lowest listed | Best bid | Offers | Orders | Bid net of 2% vs ask % |\n|---|---:|---:|---:|---:|---:|")
            for r in rows[:15]:
                L.append(f"| {md_cell(r[0])} | {r[1]:.2f} | {r[2]:.2f} | {r[3]} | {r[4]} | {r[5]*100:.1f} |")
            L.append("")

    L.append("## Paper buys and 7-day evaluation\n")
    all_rows = con.execute("SELECT status, direction, scenario, ret_exit, net_exit, buy FROM paper_trades").fetchall()
    invalid = [r for r in all_rows if r[0] == "invalid"]
    rows = [r for r in all_rows if r[0] != "invalid"]
    closed = [r for r in rows if r[0] == "closed"]
    open_ = [r for r in rows if r[0] == "open"]
    nod = [r for r in rows if r[0] == "no_data"]
    L.append(
        f"Valid paper buys: {len(rows)} (new this run: {opened}). Open: {len(open_)}. "
        f"Closed at 7 days: {len(closed)}. No data at 7 days: {len(nod)}."
    )
    L.append(f"Invalidated buys: {len(invalid)}. They stay in the database and do not count in any result.\n")
    invested = sum(r[5] for r in open_)
    L.append(
        f"Fictional capital in open buys: USD {invested:.2f} of USD {a.budget:.2f}; "
        f"available: USD {a.budget - invested:.2f}."
    )
    entry = con.execute("SELECT ret_at_entry, net_at_entry, buy FROM paper_trades WHERE status!='invalid'").fetchall()
    if entry:
        L.append(
            f"Expected net return at entry (all valid): mean {statistics.mean(r[0] for r in entry)*100:.2f}%; "
            f"median {statistics.median(r[0] for r in entry)*100:.2f}%; "
            f"expected net USD {sum(r[1] for r in entry):.2f} "
            f"({sum(r[1] for r in entry) / sum(r[2] for r in entry) * 100:.2f}% of invested capital)."
        )
    L.append("")
    if closed:
        rets = [r[3] for r in closed]
        hits = sum(1 for x in rets if x > 0)
        pnl = sum(r[4] for r in closed)
        L.append(f"- Hit rate (net > 0 at 7 days): {hits}/{len(closed)} = {hits / len(closed) * 100:.1f}%")
        L.append(f"- Mean net return: {statistics.mean(rets)*100:.2f}%; median: {statistics.median(rets)*100:.2f}%")
        L.append(f"- Worst case: {min(rets)*100:.2f}%; best case: {max(rets)*100:.2f}%")
        L.append(f"- Cumulative net result: USD {pnl:.2f}\n")
    else:
        L.append("Partial result: no paper buy has reached 7 days yet (or none opened because a market is missing).\n")
    if open_:
        L.append("| Direction | Scenario | Open | Mean expected net at entry % |\n|---|---|---:|---:|")
        grp = {}
        for r in con.execute("SELECT direction, scenario, ret_at_entry FROM paper_trades WHERE status='open'"):
            grp.setdefault((r[0], r[1]), []).append(r[2])
        for (d, sc), v in sorted(grp.items()):
            L.append(f"| {d} | {sc} | {len(v)} | {statistics.mean(v)*100:.1f} |")
        L.append("")
        L.append("### Open paper buys\n")
        L.append("| Opened (UTC) | Item | Direction | Scenario | Buy | Sell | Net USD | Net % |")
        L.append("|---|---|---|---|---:|---:|---:|---:|")
        for slot, name, direction, scenario, buy, sell, net, ret in con.execute(
            "SELECT slot, market_hash_name, direction, scenario, buy, sell_at_entry, net_at_entry, ret_at_entry "
            "FROM paper_trades WHERE status='open' ORDER BY slot, ret_at_entry DESC"
        ):
            L.append(
                f"| {slot_utc(slot):%Y-%m-%d %H:%M} | {md_cell(name)} | {direction} | {scenario} | {buy:.2f} | {sell:.2f} | {net:.2f} | {ret*100:.1f} |"
            )
        L.append("")
    if invalid:
        L.append("### Invalidated buys (excluded from results)\n")
        L.append("| Opened (UTC) | Item | Direction | Buy | Sell | Reason |")
        L.append("|---|---|---|---:|---:|---|")
        for slot, name, direction, buy, sell, reason in con.execute(
            "SELECT slot, market_hash_name, direction, buy, sell_at_entry, invalid_reason "
            "FROM paper_trades WHERE status='invalid' ORDER BY slot, ret_at_entry DESC"
        ):
            L.append(
                f"| {slot_utc(slot):%Y-%m-%d %H:%M} | {md_cell(name)} | {direction} | {buy:.2f} | {sell:.2f} | {md_cell(reason or '')} |"
            )
        L.append("")
    if slots:
        first = slot_utc(slots[0])
        L.append(
            f"First snapshot: {first:%Y-%m-%d %H:%M} UTC. 7-day evaluation becomes possible from "
            f"{(first + HOLD):%Y-%m-%d %H:%M} UTC.\n"
        )

    os.makedirs(REP, exist_ok=True)
    path = a.report or os.path.join(REP, f"report-{now:%Y-%m-%d}.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(L))
    print(path)


if __name__ == "__main__":
    main()
