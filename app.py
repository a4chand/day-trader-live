#!/usr/bin/env python3
"""day-trader-live — Flask backend + frontend for the day-trader-skill pack.

Paper trading only. No broker keys, no order placement, no financial advice.
Long side only (v2 rule). The method is the repo's, faithfully wrapped:
  scanner  -> vendor/trader-scanner/scan.py   (ORB + daily setups)
  entry    -> vendor/trader-entry/entry.py    (first completed close above range high)
  exit     -> vendor/trader-exit/exit.py      (or-mid stop, 1R/2R target, flat 15:55 ET)
  budget   -> vendor/trader-budget/size.py    (floor(max_loss / risk_per_share))
  risk     -> vendor/trader-risk/check.py     (PASS / BLOCK)
  timemachine -> vendor/trader-timemachine/timemachine.py (Monte Carlo replay)
  news     -> vendor/trader-news/news.py      (Yahoo headline RSS)
  alerts   -> vendor/trader-alerts/alerts.py (market status / stop / target / flat)
All live data is fetched SERVER-side from Yahoo Finance (query2/query1),
because Yahoo sends no CORS headers and a static browser page cannot reach it.
"""
import datetime
import gzip
import importlib.util
import json
import math
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

from flask import Flask, jsonify, request, send_from_directory

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, os.path.join(BASE, rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


scan = _load("vendor_scan", "vendor/trader-scanner/scan.py")
entry_m = _load("vendor_entry", "vendor/trader-entry/entry.py")
exit_m = _load("vendor_exit", "vendor/trader-exit/exit.py")
size_m = _load("vendor_size", "vendor/trader-budget/size.py")
risk_m = _load("vendor_risk", "vendor/trader-risk/check.py")
tm_m = _load("vendor_tm", "vendor/trader-timemachine/timemachine.py")
news_m = _load("vendor_news", "vendor/trader-news/news.py")
alerts_m = _load("vendor_alerts", "vendor/trader-alerts/alerts.py")

app = Flask(__name__, static_folder="static", static_url_path="/static")

# Liquid watchlist (~150 names). Scanning all ~5,900 Nasdaq-listed names per
# request is too heavy for a web request, so the scanner says exactly what it
# scanned: this list, its count, fetched/usable/hits.
WATCHLIST = [
    "AAPL","MSFT","NVDA","AMZN","GOOGL","GOOG","META","TSLA","AMD","NFLX","AVGO","PLTR",
    "JPM","BAC","WFC","GS","MS","C","XOM","CVX","COP","SLB","JNJ","UNH","LLY","PFE","MRK",
    "ABBV","AMGN","GILD","VRTX","WMT","COST","HD","LOW","TGT","NKE","SBUX","MCD","DIS",
    "CMCSA","VZ","T","TMUS","ADBE","CRM","ORCL","IBM","INTC","QCOM","TXN","MU","AMAT",
    "LRCX","KLAC","ADI","MRVL","SMCI","DELL","HPQ","PYPL","SQ","COIN","HOOD","SOFI","AFRM",
    "UBER","LYFT","ABNB","BKNG","MAR","HLT","DAL","UAL","AAL","LUV","BA","CAT","DE","GE",
    "HON","MMM","UNP","FDX","UPS","GM","F","RIVN","LCID","NIO","XPEV","LI","BABA","JD",
    "PDD","BIDU","TSM","ASML","NVDA","SHOP","SPOT","SNAP","PINS","ROKU","ZM","DOCU","CRWD",
    "PANW","FTNT","NET","DDOG","ZS","OKTA","MDB","SNOW","PLTR","AI","IONQ","RGTI","QBTS",
    "ARM","APP","ASTS","DKNG","PENN","MGM","WYNN","LVS","CCL","RCL","NCLH","UAL","AAL",
    "PEP","KO","PG","CL","KMB","GIS","KHC","MDLZ","HSY","COST","KR","ACI","CVS","WBA",
    "DHR","TMO","ISRG","BSX","MDT","SYK","ZTS","EW","DXCM","REGN","BIIB","MRNA","BNTX",
    "NVO","AZN","SNY","GSK","BMY","LLY","SPG","PLD","AMT","EQIX","DLR","O","VICI","PSA",
    "LIN","APD","SHW","ECL","DD","DOW","NEM","FCX","AA","X","CLF","STLD","NUE","MOS",
    "CF","ADM","BG","TSN","HRL","K","CPB","SJM","MKC","CLX","CHD","EL","ULTA","BBY",
]
WATCHLIST = sorted(set(WATCHLIST))

DEMO_SYMBOL = "TSLA"
DEMO_DATE = "2026-10-19"  # the reel day in the fixtures
ALERTS_FILE = os.path.join(BASE, "data", "alerts.json")


def now_utc():
    return datetime.datetime.utcnow()


def fetched_at():
    n = now_utc()
    et = scan.to_eastern(n)
    return {"utc": n.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "et": et.strftime("%Y-%m-%d %H:%M ET"),
            "fetched_at_et": et.strftime("%Y-%m-%d %H:%M:%S ET")}


def sanitize(obj):
    if isinstance(obj, dict):
        return {str(k): sanitize(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [sanitize(v) for v in obj]
    if isinstance(obj, (datetime.datetime, datetime.date, datetime.time)):
        return obj.isoformat()
    try:
        from decimal import Decimal
        if isinstance(obj, Decimal):
            return float(obj)
    except Exception:
        pass
    if isinstance(obj, float) and (math.isnan(obj) or math.isinf(obj)):
        return None
    return obj


def market():
    return sanitize(alerts_m.market_status(now_utc()))


def is_demo(req_args):
    return (req_args.get("demo") in ("1", "true", "yes"))


def demo_chart_text():
    with open(os.path.join(BASE, "fixtures", "TSLA-2026-10-19-5m.json"), encoding="utf-8") as fh:
        return fh.read()


def yahoo_chart_text(sym, rng="1d", interval="5m"):
    return scan.yahoo_get(scan.chart_path(sym, rng, interval))


def chart_bars(text, sym):
    """entry.parse_chart -> public bars with ET clock labels."""
    parsed = entry_m.parse_chart(text, sym)
    out = []
    for b in parsed["bars"]:
        et = scan.to_eastern(datetime.datetime.utcfromtimestamp(b["t"]))
        out.append({"t": b["t"], "time_et": et.strftime("%H:%M"), "date_et": et.strftime("%Y-%m-%d"),
                    "open": round(b["o"], 2), "high": round(b["h"], 2), "low": round(b["l"], 2),
                    "close": round(b["c"], 2), "volume": b["v"]})
    return parsed, out


def orb_from_bars(text, sym, day_et=None, cutoff_et=None):
    """Opening range + first close above it, via vendor scan.session_bars/orb_hit."""
    data = json.loads(text)
    res = data["chart"]["result"][0]
    series = scan.series_from_result(res)
    now_et = scan.to_eastern(now_utc())
    day = day_et or now_et.date()
    cutoff = cutoff_et or now_et.replace(second=0, microsecond=0)
    bars = scan.session_bars(series, day, cutoff)
    if len(bars) < 3:
        return {"bars": len(bars), "opening_range": None, "hit": None,
                "usable": False, "reason": "fewer than 3 session bars so far"}
    rng = bars[:3]
    orb = {"high": round(max(b["h"] for b in rng), 2), "low": round(min(b["l"] for b in rng), 2),
           "mid": round((max(b["h"] for b in rng) + min(b["l"] for b in rng)) / 2, 2),
           "bars": 3, "minutes": 15, "window": "09:30-09:45 ET"}
    hit = scan.orb_hit(bars, 3)
    return {"bars": len(bars), "opening_range": orb, "hit": sanitize(hit),
            "usable": scan.usable(bars, day, cutoff, 3)}


def load_alerts():
    if os.path.exists(ALERTS_FILE):
        try:
            with open(ALERTS_FILE, encoding="utf-8") as fh:
                return json.load(fh)
        except Exception:
            return []
    return []


def save_alerts(rules):
    os.makedirs(os.path.dirname(ALERTS_FILE), exist_ok=True)
    with open(ALERTS_FILE, "w", encoding="utf-8") as fh:
        json.dump(rules, fh, indent=2)


# ---------------------------------------------------------------- pages
@app.route("/")
def index():
    return send_from_directory("static", "index.html")


@app.route("/api/healthz")
def healthz():
    return jsonify({"ok": True, "paper_only": True, "long_only": True,
                    "service": "day-trader-live", "market": market(), **fetched_at()})


@app.route("/api/market")
def api_market():
    return jsonify({"market": market(), "session": "09:30-16:00 ET, Mon-Fri (NYSE)",
                    "flat_by": "15:55 ET", "entries_only": "09:45-15:30 ET",
                    "watchlist_count": len(WATCHLIST), **fetched_at()})


@app.route("/api/quote")
def api_quote():
    sym = (request.args.get("symbol") or "TSLA").strip().upper()
    demo = is_demo(request.args)
    try:
        text = demo_chart_text() if demo else yahoo_chart_text(sym, "1d", "5m")
        parsed, bars = chart_bars(text, sym)
        meta = parsed.get("meta") or {}
        price = meta.get("regularMarketPrice") or (bars[-1]["close"] if bars else None)
        prev = meta.get("previousClose") or parsed.get("prev_close")
        chg = round(price - prev, 2) if price and prev else None
        chg_pct = round(100.0 * chg / prev, 2) if chg is not None and prev else None
        return jsonify({"symbol": sym, "demo": demo, "price": price, "prev_close": prev,
                        "change": chg, "change_pct": chg_pct,
                        "day_high": meta.get("regularMarketDayHigh"),
                        "day_low": meta.get("regularMarketDayLow"),
                        "volume": meta.get("regularMarketVolume"),
                        "exchange": meta.get("exchangeName"), "name": meta.get("longName") or meta.get("shortName"),
                        "last_bar_et": bars[-1]["time_et"] if bars else None,
                        "bars": len(bars), "market": market(), **fetched_at()})
    except Exception as e:
        return jsonify({"error": str(e), "symbol": sym, "demo": demo, **fetched_at()}), 502


@app.route("/api/chart")
def api_chart():
    sym = (request.args.get("symbol") or "TSLA").strip().upper()
    interval = request.args.get("interval") or "5m"
    rng = request.args.get("range") or "1d"
    demo = is_demo(request.args)
    if interval not in ("1m", "5m"):
        return jsonify({"error": "interval must be 1m or 5m"}), 400
    try:
        if demo:
            text = demo_chart_text()
            parsed, bars = chart_bars(text, sym)
            day = datetime.date(2026, 10, 19)
            cutoff = datetime.datetime(2026, 10, 19, 16, 0)
            orb = orb_from_bars(text, sym, day_et=day, cutoff_et=cutoff)
        else:
            text = yahoo_chart_text(sym, rng, interval)
            parsed, bars = chart_bars(text, sym)
            orb = orb_from_bars(text, sym) if interval == "5m" and rng == "1d" else None
        if len(bars) > 500:
            bars = bars[-500:]
        return jsonify({"symbol": sym, "demo": demo, "interval": interval, "range": rng,
                        "bars": bars, "orb": orb, "prev_close": parsed.get("prev_close"),
                        "market": market(), **fetched_at()})
    except Exception as e:
        return jsonify({"error": str(e), "symbol": sym, "demo": demo, **fetched_at()}), 502


@app.route("/api/scan")
def api_scan():
    mode = (request.args.get("mode") or "orb").lower()
    demo = is_demo(request.args)
    limit = int(request.args.get("limit") or 150)
    symbols = WATCHLIST[:max(1, min(limit, len(WATCHLIST)))]
    if demo:
        # Real fixture replay: the reel's TSLA day, 2026-10-19, 10:15 ET.
        text = demo_chart_text()
        day = datetime.date(2026, 10, 19)
        cutoff = datetime.datetime(2026, 10, 19, 10, 15)
        orb = orb_from_bars(text, "TSLA", day_et=day, cutoff_et=cutoff)
        hit = orb.get("hit")
        hits = ([{"symbol": "TSLA", "setups": ["orb"], **{k: v for k, v in hit.items()}}]
                if hit else [])
        return jsonify({"mode": mode, "demo": True, "demo_note": "DEMO replay of the reel day 2026-10-19 10:15 ET (real fixture bars)",
                        "scanned": ["TSLA"], "scanned_count": 1, "fetched": 1, "usable": 1,
                        "hits": hits, "counts": {"requested": 1, "fetched": 1, "scanned": 1, "hits": len(hits)},
                        "market": market(), **fetched_at()})
    if mode == "daily":
        return scan_daily(symbols)
    return scan_orb(symbols)


def scan_orb(symbols):
    try:
        day, cutoff = scan.orb_window(now_utc(), None, 15, None)
    except Exception as e:
        return jsonify({"mode": "orb", "demo": False, "market": market(),
                        "market_open_for_orb": False,
                        "note": "Market is closed / too early for an opening-range scan. "
                                "Use mode=daily for the pre-market daily scan, or replay the last session's bars.",
                        "error": str(e), "scanned": [], "scanned_count": 0, "hits": [],
                        "counts": {"requested": len(symbols), "fetched": 0, "scanned": 0, "hits": 0},
                        **fetched_at()})
    try:
        stage1, failed1 = scan.fetch_spark(symbols, "1d", "5m", 0.3)

        def confirm(sym):
            text = yahoo_chart_text(sym, "1d", "5m")
            res = json.loads(text)["chart"]["result"][0]
            return scan.series_from_result(res)

        hits, counts, failed = scan.scan_orb(stage1, symbols, day, cutoff, 15,
                                             min_price=5, min_volume=0, confirm=confirm, max_confirm=200)
        return jsonify({"mode": "orb", "demo": False, "day": day.isoformat(),
                        "cutoff_et": cutoff.strftime("%H:%M"),
                        "scanned": symbols, "scanned_count": len(symbols),
                        "hits": sanitize(hits), "counts": sanitize(counts),
                        "failed": sanitize({**failed1, **failed}),
                        "note": "A hit 'matched a rule' (first completed 5m close above the opening-range high). "
                                "It is not a buy, not a prediction. Re-run before acting on it — a hit goes stale.",
                        "market": market(), **fetched_at()})
    except Exception as e:
        return jsonify({"error": str(e), "mode": "orb", **fetched_at()}), 502


def scan_daily(symbols):
    now = now_utc()
    data, failed = {}, {}

    def fetch_one(sym):
        try:
            text = yahoo_chart_text(sym, "3mo", "1d")
            res = json.loads(text)["chart"]["result"][0]
            return sym, scan.series_from_result(res)
        except Exception as e:
            return sym, None

    with ThreadPoolExecutor(max_workers=8) as ex:
        for sym, series in ex.map(fetch_one, symbols):
            if series:
                data[sym] = series
            else:
                failed[sym] = "no daily chart"
    try:
        hits, counts, last_date = scan.scan_daily(data, symbols, now, min_price=5, min_volume=1000000)
    except Exception as e:
        return jsonify({"error": str(e), "mode": "daily", **fetched_at()}), 502
    return jsonify({"mode": "daily", "demo": False,
                    "scanned": symbols, "scanned_count": len(symbols),
                    "hits": sanitize(hits), "counts": sanitize(counts),
                    "last_close_date": str(last_date),
                    "failed": failed,
                    "setups": {"breakout_20d": "last close above every close of the 20 sessions before it",
                               "bull_flag": "up >10% over the 10 sessions before the last 5, then last 5 closes inside a 5% range",
                               "reclaim_ma20": "close before was under its 20-day average, last close above it",
                               "oversold": "RSI14 (Wilder) under 30",
                               "oversold_bounce": "RSI14 was under 30 yesterday and today closed up"},
                    "note": "Daily setups are computed from daily closes only. A setup 'matched a rule' — never a buy.",
                    "market": market(), **fetched_at()})


@app.route("/api/entry")
def api_entry():
    sym = (request.args.get("symbol") or "TSLA").strip().upper()
    demo = is_demo(request.args)
    try:
        if demo:
            text = demo_chart_text()
            chart = entry_m.parse_chart(text, sym)
            now = entry_m.eastern_to_utc(datetime.datetime(2026, 10, 19, 10, 15))
            res = entry_m.evaluate(chart, now, setup="orb", or_minutes=15, interval="5m")
        else:
            chart = entry_m.get_chart(sym, "5m")
            res = entry_m.evaluate(chart, now_utc(), setup="orb", or_minutes=15, interval="5m")
        out = sanitize(entry_m.public(res))
        out.update({"demo": demo, "symbol": sym, "market": market(), **fetched_at()})
        return jsonify(out)
    except Exception as e:
        return jsonify({"error": str(e), "symbol": sym, "demo": demo, **fetched_at()}), 502


def _parse_stop(text):
    t = (text or "or-mid").strip().lower()
    if t in ("or-mid", "or_mid"):
        return "or_mid", None
    if t in ("or-low", "or_low"):
        return "or_low", None
    if t.startswith("price:"):
        return "price", Decimal(t.split(":", 1)[1])
    if t.startswith("pct:"):
        return "pct", Decimal(t.split(":", 1)[1])
    raise ValueError("stop must be or-mid, or-low, price:X or pct:X")


def _parse_target(text):
    t = (text or "2R").strip().upper()
    if t.endswith("R"):
        return "r", Decimal(t[:-1])
    if t.startswith("PRICE:"):
        return "price", Decimal(t.split(":", 1)[1])
    raise ValueError("target must be 1R, 1.5R, 2R ... or price:X")


@app.route("/api/plan", methods=["POST"])
def api_plan():
    body = request.get_json(force=True, silent=True) or {}
    try:
        sym = str(body.get("symbol") or "TSLA").strip().upper()
        entry_price = float(body["entry"])
        or_high = float(body["or_high"])
        or_low = float(body["or_low"])
        stop_rule, stop_param = _parse_stop(body.get("stop") or "or-mid")
        target_rule, target_param = _parse_target(body.get("target") or "2R")
        c = exit_m.compute(entry_price, stop_rule, stop_param, target_rule, target_param,
                           or_high=or_high, or_low=or_low)
        plan = {"symbol": sym, "side": "buy", "setup": "orb",
                "date": body.get("date") or scan.to_eastern(now_utc()).date().isoformat(),
                "entry": float(c["entry"]), "stop": float(c["stop"]),
                "stop_label": c["stop_label"], "stop_detail": c["stop_detail"],
                "target": float(c["target"]), "target_r": float(c["target_r"]),
                "target_label": c["target_label"], "risk_per_share": float(c["risk"]),
                "reward_risk": float(c["reward_risk"]),
                "entry_time": body.get("entry_time") or "",
                "flat_by": "15:55 ET",
                "note": "A stop is a plan, not a guarantee: a gap or a fast market can fill past it. "
                        "Flat by 15:55 ET, win or lose — no overnight hold. Long side only."}
        return jsonify({"plan": plan, "demo": bool(body.get("demo")), **fetched_at()})
    except Exception as e:
        return jsonify({"error": str(e), **fetched_at()}), 400


@app.route("/api/size", methods=["POST"])
def api_size():
    body = request.get_json(force=True, silent=True) or {}
    try:
        plan = body.get("plan") or {}
        budget = float(body.get("account_size") or body.get("budget") or 0)
        max_loss = float(body.get("max_loss_per_trade") or body.get("max_loss_per_trade_usd") or 50)
        cfg = dict(size_m.DEFAULTS)
        cfg.update({"budget": budget, "max_loss_per_trade_usd": max_loss,
                    "paper": True})
        for k in ("cash_buffer_pct", "max_position_pct", "max_order_usd", "min_order_usd",
                  "max_daily_loss_usd", "max_trades_per_day", "min_reward_risk"):
            if body.get(k) is not None:
                cfg[k] = body[k]
        s = size_m.size_trade(plan, cfg, budget=budget)
        order = size_m.bracket_order(s)
        return jsonify({"sizing": sanitize(s),
                        "proposal": sanitize(order),
                        "paper_only": True,
                        "note": "A PROPOSAL only — nothing was placed. shares = floor(max_loss_per_trade / risk_per_share), "
                                "then capped by position cap, max order and cash. If qty is 0 the trade is refused, not shrunk.",
                        **fetched_at()})
    except Exception as e:
        return jsonify({"error": str(e), **fetched_at()}), 400


@app.route("/api/risk", methods=["POST"])
def api_risk():
    body = request.get_json(force=True, silent=True) or {}
    try:
        plan = body.get("plan") or {}
        order = body.get("order")
        if order is None:
            budget = float(body.get("account_size") or body.get("budget") or 5000)
            max_loss = float(body.get("max_loss_per_trade") or 50)
            cfg0 = dict(size_m.DEFAULTS)
            cfg0.update({"budget": budget, "max_loss_per_trade_usd": max_loss, "paper": True})
            s = size_m.size_trade(plan, cfg0, budget=budget)
            order = size_m.bracket_order(s)
            if order is None:
                return jsonify({"verdict": "BLOCK", "results": [],
                                "reason": s.get("refusal") or "no order: sizing refused it",
                                **fetched_at()})
        cfg = dict(risk_m.DEFAULTS)
        cfg.update({"paper": True})
        for k in ("max_loss_per_trade_usd", "max_daily_loss_usd", "max_trades_per_day",
                  "max_orders_per_day", "min_reward_risk", "max_position_pct",
                  "max_order_usd", "min_order_usd", "cash_buffer_pct",
                  "no_entries_before", "no_entries_after", "flat_by"):
            if body.get(k) is not None:
                cfg[k] = body[k]
        if body.get("account_size") or body.get("budget"):
            cfg["budget"] = float(body.get("account_size") or body.get("budget"))
        sym = str(order.get("symbol") or plan.get("symbol") or "").upper()
        price = body.get("price") or plan.get("entry")
        prices = {sym: float(price)} if price else {}
        result = risk_m.check([order], cfg, portfolio=None, prices=prices, state=None, now=now_utc())
        verdict = "PASS" if result.get("block", 0) == 0 else "BLOCK"
        return jsonify({"verdict": verdict, "results": sanitize(result.get("results", [])),
                        "pass": result.get("pass"), "block": result.get("block"),
                        "warnings": sanitize(result.get("warnings", [])),
                        "note": "A PASS is a rules check, not a recommendation. Paper only — nothing was placed.",
                        **fetched_at()})
    except Exception as e:
        return jsonify({"error": str(e), **fetched_at()}), 400


@app.route("/api/timemachine", methods=["POST"])
def api_timemachine():
    body = request.get_json(force=True, silent=True) or {}
    try:
        sym = str(body.get("symbol") or "TSLA").strip().upper()
        demo = bool(body.get("demo"))
        replays = int(body.get("replays") or 2000)
        replays = max(100, min(replays, 10000))
        if demo:
            with open(os.path.join(BASE, "fixtures", "TSLA-60d5m.json"), encoding="utf-8") as fh:
                text = fh.read()
            now = datetime.datetime(2026, 10, 19, 20, 0)  # 16:00 ET on the reel day
            raw = {"symbol": "TSLA", "side": "buy", "date": "2026-10-19", "setup": "orb",
                   "entry": float(body.get("entry") or 364.18),
                   "stop": float(body.get("stop") or 358.32),
                   "target": float(body.get("target") or 370.04),
                   "entry_time": body.get("entry_time") or "10:15 AM",
                   "opening_range": {"minutes": 15, "high": 362.18, "low": 354.47},
                   "stop_rule": body.get("stop_rule") or "or_mid", "interval": "5m"}
        else:
            text = tm_m.fetch_chart(sym)
            now = now_utc()
            raw = {"symbol": sym, "side": "buy",
                   "date": body.get("date") or scan.to_eastern(now).date().isoformat(),
                   "setup": "orb",
                   "entry": float(body["entry"]), "stop": float(body["stop"]),
                   "target": float(body["target"]),
                   "entry_time": body["entry_time"],
                   "opening_range": {"minutes": 15,
                                     "high": float(body.get("or_high")) if body.get("or_high") else None,
                                     "low": float(body.get("or_low")) if body.get("or_low") else None},
                   "stop_rule": body.get("stop_rule") or "auto", "interval": "5m"}
            raw["opening_range"] = {k: v for k, v in raw["opening_range"].items() if v is not None}
        plan = tm_m.normalize_plan(raw)
        doc = tm_m.time_machine(text, plan, now, replays=replays, seed=19)
        mc = doc.get("mc") or {}
        return jsonify({"demo": demo, "symbol": sym, "replays": replays, "seed": 19,
                        "target_first_pct": round(100 * mc.get("p_target", 0), 1),
                        "stop_first_pct": round(100 * mc.get("p_stop", 0), 1),
                        "still_open_pct": round(100 * mc.get("p_neither", 0), 1),
                        "median_close": mc.get("median_close"), "avg_R": mc.get("avg_R"),
                        "verdict": doc.get("verdict"), "verdict_notes": doc.get("verdict_notes"),
                        "history": sanitize(doc.get("history")),
                        "note": doc.get("note"),
                        "warnings": doc.get("warnings"),
                        "honest": "A simulation, not a prediction. Odds from the stock's own recent 5m bars — "
                                  "earnings, news and halts can do things those sessions never did.",
                        **fetched_at()})
    except Exception as e:
        return jsonify({"error": str(e), **fetched_at()}), 400


@app.route("/api/alerts", methods=["GET", "POST"])
def api_alerts():
    if request.method == "POST":
        body = request.get_json(force=True, silent=True) or {}
        rules = load_alerts()
        rule = {"symbol": str(body.get("symbol") or "").strip().upper(),
                "kind": body.get("kind") or "stop",
                "price": float(body["price"]) if body.get("price") else None,
                "note": body.get("note") or "",
                "created_et": fetched_at()["fetched_at_et"]}
        if not rule["symbol"]:
            return jsonify({"error": "symbol is required"}), 400
        rules.append(rule)
        save_alerts(rules)
        return jsonify({"added": rule, "alerts": rules, **fetched_at()})
    rules = load_alerts()
    evaluated = []
    for r in rules:
        item = dict(r)
        try:
            text = yahoo_chart_text(r["symbol"], "1d", "5m")
            parsed, bars = chart_bars(text, r["symbol"])
            price = (parsed.get("meta") or {}).get("regularMarketPrice") or bars[-1]["close"]
            item["last_price"] = price
            if r.get("price"):
                if r["kind"] == "stop" and price <= r["price"]:
                    item["status"] = "HIT — stop price reached"
                elif r["kind"] == "target" and price >= r["price"]:
                    item["status"] = "HIT — target price reached"
                else:
                    item["status"] = "watching"
            else:
                item["status"] = "watching"
        except Exception as e:
            item["status"] = "price unavailable: %s" % e
        evaluated.append(item)
    return jsonify({"alerts": evaluated,
                    "kinds": ["stop — rings when the stop price is hit",
                              "target — rings when the target price is hit",
                              "flat — flatten whatever is still open by 15:55 ET"],
                    "market": market(), **fetched_at()})


@app.route("/api/news")
def api_news():
    tickers = [t.strip().upper() for t in (request.args.get("tickers") or "TSLA").split(",") if t.strip()]
    demo = is_demo(request.args)
    try:
        if demo:
            items = [{"ticker": "TSLA", "title": "Tesla-SpaceX Merger Mania Strikes Wall Street Ahead of Earnings",
                      "source": "Yahoo Finance", "kind": "headline",
                      "time": "2026-10-19 08:04 ET", "link": "",
                      "summary": "Demo headline from the reel morning (real fixture). Tesla reports this week."}]
            return jsonify({"tickers": tickers, "demo": True, "items": items, **fetched_at()})
        fetcher = news_m.Fetcher(sec_ua=None)
        state = {}
        items = news_m.collect(fetcher, tickers, state, sec=False)
        picked = news_m.select(items, state, datetime.datetime.now(datetime.timezone.utc), hours=48, show_all=True)
        out = []
        for it in picked[:30]:
            d = dict(it)
            t = d.get("time")
            d["time"] = t.isoformat() if hasattr(t, "isoformat") else str(t)
            out.append(sanitize(d))
        return jsonify({"tickers": tickers, "demo": False, "items": out,
                        "count": len(out), **fetched_at()})
    except Exception as e:
        return jsonify({"error": str(e), "tickers": tickers, **fetched_at()}), 502


@app.route("/api/watchlist")
def api_watchlist():
    return jsonify({"watchlist": WATCHLIST, "count": len(WATCHLIST), **fetched_at()})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    app.run(host="0.0.0.0", port=port)
