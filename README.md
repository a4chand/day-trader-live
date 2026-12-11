# Day Trader Live

A live web dashboard built from the [day-trader-skill](https://github.com/Jakeschincariol/day-trader-skill) pack (MIT) — scanner, news, entry timer, exit planner, Time Machine, budget sizer, risk check and alerts — as a standalone Flask app you can open on your phone.

**Expected live URL (after you deploy on Railway): https://day-trader-live-production.up.railway.app**

> **PAPER TRADING ONLY — no real orders. Long side only. Not financial advice.**
> This app cannot place an order. There are no broker keys anywhere in it.

## What it does (the repo's method, faithfully)

- **Scanner** — opening-range breakout (ORB): range = first 15 min of the session (9:30, 9:35, 9:40 five-minute bars); a hit is the first completed 5m bar **closing** above the range high. Daily setups (pre-market): 20-day closing-high breakout, bull flag, reclaim MA20, oversold RSI14 < 30, oversold bounce. A hit "matched a rule" — never "a buy".
- **Entry timer** — trigger = first completed bar closing above the range high (a wick above does NOT count). Entries only 09:45–15:30 ET. Statuses: waiting / triggered (time + price) / expired.
- **Exit planner** — stop default = opening-range midpoint, rounded down to the cent; target 1R or 2R (target = entry + R × risk); risk/share = entry − stop; flat by 15:55 ET, no overnight hold. Refuses stop ≥ entry, target ≤ entry, risk < 0.05% of price.
- **Budget sizer** — shares = floor(max loss per trade ÷ risk per share), capped by position cap, max order and cash.
- **Risk check** — PASS / BLOCK against max loss, daily loss limit, trades/day, reward:risk, entry window, position size, cash.
- **Time Machine** — Monte Carlo replay of the rest of the session (2,000 sims in the app; the repo uses 10,000) drawn from the stock's own recent 5m bars, plus the same setup's real historical outcomes. Honest odds (target-first %, stop-first %, still-open %) — never a promise.
- **Alerts** — stop hit, target hit, flat by close. **News** — headlines for watched tickers.
- **Market hours** — US market 09:30–16:00 ET. When closed, the app says so plainly and shows the last session's bars + the pre-market daily scan.

## Why it needs a server

Yahoo Finance sends **no CORS headers**, so a pure static browser page cannot fetch Yahoo directly (and every public CORS proxy tested failed). This app therefore fetches Yahoo **server-side** (query2/query1, same as the repo's tools) and serves the results to the phone. Do not deploy it as a static site — it will not be live.

## The scanner's watchlist

Scanning all ~5,900 Nasdaq-listed names per web request is too heavy, so the scanner runs over a liquid watchlist of ~150 names (see `WATCHLIST` in `app.py`). Every scan response says exactly what was scanned: symbols, fetched, usable, hits.

## Demo mode

Tap **DEMO** in the app: it replays the reel day with the repo's real fixture bars (TSLA, Mon 2026-10-19 — range 354.47–362.18, trigger 10:15 at $364.18, stop 358.32, target 370.04 at 1R), clearly labelled DEMO, so the whole flow works even when live data is blocked.

## API

| Endpoint | What |
| --- | --- |
| `GET /api/healthz` | ok + market status |
| `GET /api/market` | market open/closed, next open |
| `GET /api/quote?symbol=TSLA` | live price, change, day high/low |
| `GET /api/chart?symbol=TSLA&interval=5m&range=1d` | 5m bars + opening range + ORB hit |
| `GET /api/scan?mode=orb\|daily` | scanner hits + exact counts |
| `GET /api/entry?symbol=TSLA` | waiting / triggered / expired |
| `POST /api/plan` | exit plan (entry, orHigh, orLow, stop, target) |
| `POST /api/timemachine` | Monte Carlo odds + history replay |
| `POST /api/size` | shares + paper proposal |
| `POST /api/risk` | PASS / BLOCK |
| `GET/POST /api/alerts` | stop / target / flat alerts |
| `GET /api/news?tickers=TSLA,SPY` | headlines |

Every live response includes a fetch time (`fetched_at_et`).

## Run locally

```bash
pip install -r requirements.txt
python3 app.py            # http://localhost:5000
```

## Deploy

See [DEPLOY.md](DEPLOY.md) — Railway, service name must be exactly `day-trader-live`, start command `gunicorn app:app --bind 0.0.0.0:$PORT --workers 2 --timeout 120`.

## Files

- `app.py` — Flask backend; wraps the vendored repo tools, serves the frontend.
- `static/` — single-page dashboard (`index.html`, `app.js`, `style.css`), mobile-fit.
- `vendor/trader-*/` — the repo's original Python tools + SKILL.md files, copied unchanged (logic kept faithful; `app.py` imports and calls them).
- `fixtures/` — the repo's real TSLA fixture bars used by Demo mode.

## Fine print (from the repo)

Not financial advice. Most people who day trade lose money. A stop is a plan, not a guarantee. The Time Machine is a simulation, not a prediction. Yahoo Finance's chart endpoint is free and unofficial — it can lag, change or rate-limit.
