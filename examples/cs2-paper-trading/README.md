# CS2 skin spread experiment (paper trading only)

This folder is a standalone copy of a paper-trading experiment: collect public CS2 prices from two marketplaces, then score hypothetical cross-market spreads after seller fees.

It is **not** a trading bot. It does not log in, hold inventory, place orders, or talk to Steam.

## What it uses

| Source | Endpoint | Auth |
|---|---|---|
| DMarket aggregated prices | `POST https://api.dmarket.com/marketplace-api/v1/aggregated-prices` | none |
| Waxpeer prices | `GET https://api.waxpeer.com/v1/prices?game=csgo&minified=0` | none |

Waxpeer integer prices use `1000 = 1 USD`. The collector omits `include_hold`, so items with a trade lock are excluded. See [Waxpeer prices docs](https://docs.waxpeer.com/api/buy-items/prices) and [Waxpeer terms](https://waxpeer.com/terms) (automated access via the public API is addressed in the terms).

DMarket's older `/exchange/v1/market/items` endpoint is retired, and `/marketplace-api/v2/offers` requires authentication. This example uses the public aggregated-prices endpoint only.

## Steam Terms of Service

Valve's Steam Subscriber Agreement and Steam Web API terms restrict automated interaction with Steam, including scraping the Community Market and automating trades. **This experiment does not use Steam automation, Steam cookies, or the Steam Community Market.** Prices come only from DMarket and Waxpeer public APIs. Do not extend these scripts to log into Steam or to move items.

If you later trade for real, you are responsible for each marketplace's terms, tax rules, and trade-hold risk. This repo does not do that.

## Fee assumptions

Checked 28 December 2026. Fees change; re-check before drawing conclusions.

| Market | Seller fee used here | Notes |
|---|---|---|
| DMarket | 2% | Base CS2 sell fee. Illiquid skins can be charged more, up to about 10%. [DMarket fees](https://support.dmarket.com/hc/en-us/articles/25141430592401-DMarket-Fees) |
| Waxpeer | 6% | 6% without the mobile app connected; 2% with the app. The script uses 6%. [Waxpeer fees](https://waxpeer.com/faq/fees-sell) |

Net = sell price × (1 − seller fee on the sell market) − buy price.

The model **does not** include deposits, withdrawals, FX, failed trades, or the chance that a listed item never sells. A positive paper net is not realized profit.

## Paper-buy rules

- Open a paper buy only when expected net after the seller fee is positive.
- Instant sale: allowed against the destination market's best buy order, if at least one buy order exists.
- Listed sale: the listing cannot sit more than 15% above the destination best buy order. If that market does not publish buy orders (Waxpeer), compare against the median listed price of the item across markets in the same snapshot.
- Discard expected net returns above 50% as outliers.
- Minimum liquidity: Waxpeer quantity ≥ 3; DMarket offers ≥ 5. Minimum buy price: USD 1.
- At most one open paper buy per item, any direction or scenario.
- Fictional budget: USD 500 across open paper buys; USD 50 max per buy (one unit). Closing a paper buy frees that fictional capital.
- Among valid candidates, higher expected net return first. Each comparable 30-minute slot is processed once.

These USD figures are **experiment parameters**, not anyone's account balance.

Evaluation waits 7 days (the usual CS2 trade-hold window) and marks the paper buy to the sell price on the first snapshot in that window, plus a tolerance.

## Run it

Python 3.10+; standard library only.

```bash
cd examples/cs2-paper-trading
python3 recolector.py
python3 analizar.py
```

`recolector.py` writes:

- `db/skins.sqlite` — snapshots and prices
- `logs/collector.jsonl` — append-only log
- `snapshots/<slot>_<market>.json.gz` — raw responses

`analizar.py` writes `reports/report-YYYY-MM-DD.md`.

Useful flags:

```bash
python3 recolector.py --force          # refetch the current slot
python3 analizar.py --budget 500 --max-buy 50
```

To collect every 30 minutes, use cron or any scheduler on the machine that runs the collector:

```cron
*/30 * * * * cd /path/to/examples/cs2-paper-trading && python3 recolector.py
15 8 * * * cd /path/to/examples/cs2-paper-trading && python3 analizar.py
```

The collector is idempotent per slot and uses a lock file so two copies do not run at once. Waxpeer is called at most once per 300 seconds.

Runtime files under `db/`, `logs/`, `snapshots/`, and `reports/` are gitignored.

## Limits

- Public aggregated prices can lag the live order book.
- Attribute-specific listings (float, phase, pattern) are collapsed into one `market_hash_name`.
- A listed sell price is an ask, not a fill.
- Rate limits, empty catalogs, and HTTP errors are recorded; they are not bypassed.
- Results from a short window are not evidence of a durable edge.
