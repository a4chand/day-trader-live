# Deploy — Day Trader Live on Railway

The app is **not live until you do these steps** — nobody else can log into your Railway dashboard for you. The steps below are the whole deploy; it takes about 5 minutes.

**Expected app URL after deploy: https://day-trader-live-production.up.railway.app**

## Steps

1. **Push is already done** — the code is in GitHub repo `a4chand/day-trader-live`, branch `main`.
2. Open [railway.app](https://railway.app) and log in (your own account).
3. Click **New Project → Deploy from GitHub repo**.
4. Pick the repo **`a4chand/day-trader-live`** (if it is not listed, connect your GitHub account to Railway first, then pick it).
5. Railway creates a service from the repo. **Rename the service to exactly `day-trader-live`** — click the service → Settings → Service Name → `day-trader-live` → save. This is what makes the default domain `day-trader-live-production.up.railway.app`.
6. **Start command** — the repo already has a `Procfile` with:
   `gunicorn app:app --bind 0.0.0.0:$PORT --workers 2 --timeout 120`
   If Railway asks for a start command, paste exactly that. No other settings are needed (no environment variables, no database, no keys).
7. Click **Deploy** (or Redeploy) and wait for the build to finish (Python installs `flask` + `gunicorn` from `requirements.txt`).
8. Open the URL: **https://day-trader-live-production.up.railway.app**

## Verify it is live

- Open the URL — the dashboard should load with the "PAPER TRADING ONLY" banner.
- Open **https://day-trader-live-production.up.railway.app/api/healthz** — it should return `{"ok": true, ...}`.
- Open **https://day-trader-live-production.up.railway.app/api/quote?symbol=TSLA** — it should return a real TSLA price and a `fetched_at_et` time.
- If the market is closed when you check, the app says "MARKET CLOSED" plainly and shows the last session's bars + the daily scan — that is correct behaviour, not an error.

## Notes

- The app fetches Yahoo Finance **server-side** — that is why it must run on Railway (or any server), not as a static page. A static page cannot reach Yahoo (no CORS headers).
- Nothing to configure: no API keys, no broker keys, no database. Paper trading only, by design.
- If a deploy fails, check the Railway build logs: the usual cause is the Python build step; redeploying once usually clears it.
- To update the app later: push new code to the same GitHub repo and Railway redeploys it (or click Redeploy in the Railway dashboard).
