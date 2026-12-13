"""Swing-trading signal engine for NSE stocks. Signals only: it never places orders.

Rules (long-only, delivery):
  market filter  Nifty 50 above its 200-day average, else no new buys
  buy            stocks in an uptrend (close > 50DMA > 200DMA, 200DMA rising),
                 strongest 6-month momentum first, whenever a slot is free
  size           risk a fixed % of equity per trade, capped at equity / max_positions
  sell           trailing stop (highest close - k x ATR) or a close below the 50DMA
Signals are computed on the close and acted on at the next day's open.
"""
import datetime as dt
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import requests

ROOT = Path(__file__).parent
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


# ---------- data ----------

def fetch(symbol):
    """10y of daily OHLCV from Yahoo, split-adjusted. None if unavailable."""
    for attempt in range(3):
        host = "query1" if attempt % 2 == 0 else "query2"
        try:
            r = requests.get(f"https://{host}.finance.yahoo.com/v8/finance/chart/{symbol}",
                             params={"range": "10y", "interval": "1d"},
                             headers={"User-Agent": "Mozilla/5.0"}, timeout=10)
            if r.status_code == 404:
                return None
            r.raise_for_status()
            res = r.json()["chart"]["result"][0]
            df = pd.DataFrame(res["indicators"]["quote"][0],
                              index=pd.to_datetime(res["timestamp"], unit="s").normalize())
            df = df.dropna()
            df = df[~df.index.duplicated(keep="last")]
            now = dt.datetime.now(IST)
            # a bar fetched before the close is still moving: never signal on it
            if len(df) and df.index[-1].date() == now.date() and now.time() < dt.time(15, 35):
                df = df.iloc[:-1]
            return df
        except Exception:
            time.sleep(attempt + 1)
    return None


def clean(P):
    """Blank any bar whose close moved more than 40% in a day: a bad tick or an unadjusted corporate action.

    No bar is safer than a wrong one: a false 10x print would mark the portfolio up, drag the stop
    above the real price and sell a good position the next morning.
    """
    bad = (P["close"] / P["close"].shift(1) - 1).abs() > 0.4
    return {f: df.mask(bad) for f, df in P.items()}


def load_market(symbols):
    nifty = fetch("^NSEI")
    if nifty is None:
        raise RuntimeError("Could not fetch Nifty 50 prices. Nothing was changed; try again in a few minutes.")
    with ThreadPoolExecutor(8) as pool:  # ~190 requests: a few seconds in parallel instead of minutes
        fetched = dict(zip(symbols, pool.map(lambda s: fetch(s + ".NS"), symbols)))
    frames = {s: df for s, df in fetched.items() if df is not None and len(df) >= 250}
    failed = [s for s in symbols if s not in frames]
    if len(failed) > len(symbols) / 2:
        raise RuntimeError(f"Prices failed to download for {len(failed)} of {len(symbols)} stocks. Nothing was changed.")
    P = {f: pd.DataFrame({s: d[f] for s, d in frames.items()}).reindex(nifty.index)
         for f in ("open", "high", "low", "close", "volume")}
    return clean(P), nifty["close"], failed


def indicators(P, nifty, cfg):
    c, h, l, v = P["close"], P["high"], P["low"], P["volume"]
    pc = c.shift(1)
    tr = np.maximum(h - l, np.maximum((h - pc).abs(), (l - pc).abs()))
    sma50, sma200 = c.rolling(50).mean(), c.rolling(200).mean()
    uptrend = (c > sma50) & (sma50 > sma200) & (sma200 > sma200.shift(20)) \
        & ((c * v).rolling(20).mean() > cfg["min_turnover_cr"] * 1e7)
    return {
        "atr": tr.rolling(14).mean(), "sma50": sma50, "entry": uptrend, "mom": c.pct_change(126),
        "risk_on": nifty > nifty.rolling(200).mean(),
    }


# ---------- engine (shared by the backtest and the live model portfolio) ----------

def new_state(budget, last_date=None):
    return {"budget": budget, "cash": float(budget), "positions": {}, "orders": [],
            "trades": [], "events": [], "equity": [], "last_date": last_date}


def _sell(st, sym, price, reason, date, cfg):
    p = st["positions"].pop(sym)
    cost = cfg["cost_pct_per_side"] / 100
    proceeds = p["qty"] * price * (1 - cost) - cfg["dp_charge_per_sell"]
    st["cash"] += proceeds
    pnl = proceeds - p["qty"] * p["entry"] * (1 + cost)
    st["trades"].append({"symbol": sym, "qty": p["qty"], "entry": p["entry"], "entry_date": p["entry_date"],
                         "exit": round(price, 2), "exit_date": date, "pnl": round(pnl, 2), "reason": reason})
    st["events"].append({"date": date, "type": "SOLD", "symbol": sym,
                         "text": f"Sold {p['qty']} @ ₹{price:.2f} ({reason}), P&L ₹{pnl:.0f}"})


def step(st, day, cfg):
    """Advance the portfolio by one trading day, then queue orders for the next open."""
    date, pos = day["date"], st["positions"]
    cost = cfg["cost_pct_per_side"] / 100

    # 1. yesterday's orders fill at today's open (sells first, they free the cash)
    for o in sorted(st["orders"], key=lambda o: o["side"] != "SELL"):
        sym, op = o["symbol"], day["open"].get(o["symbol"], np.nan)
        if not op > 0:
            continue
        if o["side"] == "SELL":
            if sym in pos:
                _sell(st, sym, op, o["reason"], date, cfg)
            continue
        if op > o["ref"] * (1 + cfg["max_gap_pct"] / 100) or op <= o["stop"]:
            st["events"].append({"date": date, "type": "SKIPPED", "symbol": sym,
                                 "text": f"Buy skipped: opened at ₹{op:.2f}, outside the planned range"})
            continue
        qty = min(o["qty"], int(st["cash"] / (op * (1 + cost))))
        if qty < 1:
            continue
        st["cash"] -= qty * op * (1 + cost)
        pos[sym] = {"qty": qty, "entry": round(op, 2), "entry_date": date,
                    "stop": o["stop"], "high": op, "last": op}
        st["events"].append({"date": date, "type": "BOUGHT", "symbol": sym,
                             "text": f"Bought {qty} @ ₹{op:.2f}, stop ₹{o['stop']:.2f}"})
    st["orders"] = []

    # 2. intraday stop-loss hits (a gap below the stop fills at the open, not the stop)
    for sym, p in list(pos.items()):
        lo = day["low"].get(sym, np.nan)
        if lo <= p["stop"]:
            _sell(st, sym, min(day["open"][sym], p["stop"]), "stop-loss hit", date, cfg)

    # 3. end of day: trail stops up, queue trend exits
    for sym, p in pos.items():
        c = day["close"].get(sym, np.nan)
        if not c > 0:
            continue
        p["last"], p["high"] = c, max(p["high"], c)
        trail = np.floor((p["high"] - cfg["atr_stop_mult"] * day["atr"][sym]) * 20) / 20
        if trail > p["stop"]:
            p["stop"] = trail
        if c < day["sma50"][sym]:
            st["orders"].append({"side": "SELL", "symbol": sym, "qty": p["qty"], "ref": round(c, 2),
                                 "reason": "closed below 50-day average"})

    st["equity"].append([date, round(plan_buys(st, day, cfg), 2)])
    st["last_date"] = date


def plan_buys(st, day, cfg):
    """Queue buys for the next open, strongest momentum first, sized to the account. Returns equity."""
    pos = st["positions"]
    equity = st["cash"] + sum(p["qty"] * p["last"] for p in pos.values())
    if day["risk_on"]:
        slots, cash = cfg["max_positions"] - len(pos), st["cash"]
        for sym in day["mom"][day["entry"]].sort_values(ascending=False).index:
            if slots < 1:
                break
            if sym in pos:
                continue
            c = day["close"][sym]
            stop = np.floor((c - cfg["atr_stop_mult"] * day["atr"][sym]) * 20) / 20
            if not stop > c / 2:  # a stop this far away means the price history is broken, not that the stock is volatile
                continue
            qty = int(min(equity * cfg["risk_per_trade_pct"] / 100 / (c - stop),
                          equity / cfg["max_positions"] / c, cash / c))
            if qty < 1:  # one share costs more than this budget allows per position
                continue
            st["orders"].append({"side": "BUY", "symbol": sym, "qty": qty, "ref": round(c, 2), "stop": stop,
                                 "reason": f"Strong uptrend, 6-month momentum {day['mom'][sym]:+.0%}"})
            cash -= qty * c
            slots -= 1
    return equity


def adopt(st, holdings, day, cfg):
    """Make the model's positions match the broker's, for stocks the bot trades. Cash absorbs the cost difference."""
    pos = st["positions"]
    for sym in sorted(set(pos) | set(holdings)):
        close = day["close"].get(sym, np.nan)
        if not close > 0:  # not a stock the bot trades (or no price today): leave it alone
            continue
        real, model = holdings.get(sym), pos.get(sym)
        qty = int(real["qty"]) if real else 0
        if model and model["qty"] == qty and abs(model["entry"] - real["avg_price"]) < 0.01:
            continue
        st["cash"] += (model["qty"] * model["entry"] if model else 0) - (qty * real["avg_price"] if qty else 0)
        if qty:
            stop = np.floor((close - cfg["atr_stop_mult"] * day["atr"][sym]) * 20) / 20
            pos[sym] = dict(model or {"entry_date": day["date"], "stop": stop, "high": close, "last": close},
                            qty=qty, entry=round(real["avg_price"], 2))
        else:
            del pos[sym]
        st["events"].append({"date": day["date"], "type": "SYNCED", "symbol": sym,
                             "text": f"Set to {qty} shares to match Upstox (the bot had {model['qty'] if model else 0})"})


def day_at(P, I, i):
    day = {k: P[k].iloc[i] for k in ("open", "low", "close")}
    day.update({k: I[k].iloc[i] for k in ("atr", "sma50", "entry", "mom")})
    day.update(date=str(P["close"].index[i].date()), risk_on=bool(I["risk_on"].iloc[i]))
    return day


def run(st, P, I, start, cfg):
    for i in range(start, len(P["close"])):
        step(st, day_at(P, I, i), cfg)
    return st


# ---------- reporting ----------

def _cagr_dd(s):
    years = (s.index[-1] - s.index[0]).days / 365.25
    return (s.iloc[-1] / s.iloc[0]) ** (1 / years) - 1, (s / s.cummax() - 1).min()


def backtest(P, I, nifty, cfg):
    st = run(new_state(cfg["budget"]), P, I, 220, cfg)
    eq = pd.Series({pd.Timestamp(d): v for d, v in st["equity"]})
    bench = nifty.reindex(eq.index).ffill()
    cagr, dd = _cagr_dd(eq)
    ncagr, ndd = _cagr_dd(bench)
    pnl = np.array([t["pnl"] for t in st["trades"]])
    wins, losses = pnl[pnl > 0], pnl[pnl <= 0]
    weekly = pd.DataFrame({"s": eq / eq.iloc[0] * 100, "n": bench / bench.iloc[0] * 100}).iloc[::5]
    return {
        "from": str(eq.index[0].date()), "to": str(eq.index[-1].date()), "start": cfg["budget"],
        "final": round(eq.iloc[-1]), "cagr": cagr, "max_dd": dd, "nifty_cagr": ncagr, "nifty_dd": ndd,
        "trades": len(pnl), "win_rate": len(wins) / max(len(pnl), 1),
        "avg_win": wins.mean() if len(wins) else 0, "avg_loss": losses.mean() if len(losses) else 0,
        "profit_factor": wins.sum() / -losses.sum() if losses.sum() < 0 else None,
        "curve": [[str(d.date()), round(r.s, 1), round(r.n, 1)] for d, r in weekly.iterrows()],
    }


def report(st, P, I, nifty, bt, failed, cfg, broker=None):
    c, last = P["close"].iloc[-1], P["close"].index[-1]
    if broker:  # which broker holdings the bot manages: only stocks in its universe
        broker = dict(broker, holdings=[dict(h, managed=h["symbol"] in c.index) for h in broker["holdings"]])
    equity = st["equity"][-1][1] if st["equity"] else st["cash"]
    queued = list(st["positions"]) + [o["symbol"] for o in st["orders"]]
    affordable = I["entry"].iloc[-1] & (c <= equity / cfg["max_positions"])
    watch = I["mom"].iloc[-1][affordable].drop(queued, errors="ignore").nlargest(8)
    return {
        "date": str(last.date()), "generated": dt.datetime.now(IST).strftime("%d %b %Y, %H:%M IST"),
        "risk_on": bool(I["risk_on"].iloc[-1]), "nifty": round(nifty.iloc[-1], 1),
        "nifty_200dma": round(nifty.rolling(200).mean().iloc[-1], 1),
        "budget": cfg["budget"], "equity": equity, "cash": round(st["cash"], 2),
        "max_gap_pct": cfg["max_gap_pct"], "orders": st["orders"],
        "positions": [{"symbol": s, **p} for s, p in st["positions"].items()],
        "events": st["events"][-15:][::-1], "trades": st["trades"][-30:][::-1],
        "watchlist": [{"symbol": s, "close": round(c[s], 2), "mom": round(m, 3)} for s, m in watch.items()],
        "live_equity": st["equity"][-250:], "backtest": bt, "failed": failed,
        "universe": P["close"].shape[1], "broker": broker,
    }


def message(d):
    lines = [f"📊 {d['date']} | Market {'RISK-ON' if d['risk_on'] else 'RISK-OFF (no new buys)'}"]
    for o in d["orders"]:
        if o["side"] == "BUY":
            lines.append(f"🟢 BUY {o['qty']} x {o['symbol']} near ₹{o['ref']} (≈₹{o['qty'] * o['ref']:.0f}), "
                         f"stop-loss ₹{o['stop']}")
        else:
            lines.append(f"🔴 SELL {o['qty']} x {o['symbol']} at open ({o['reason']})")
    lines += [f"ℹ️ {e['symbol']}: {e['text']}" for e in d["events"] if e["date"] == d["date"]]
    if not d["orders"]:
        lines.append("No new orders for tomorrow.")
    lines += [f"✋ HOLD {p['symbol']} x {p['qty']}, keep stop at ₹{p['stop']}" for p in d["positions"]
              if p["symbol"] not in {o["symbol"] for o in d["orders"]}]
    lines.append(f"Portfolio ₹{d['equity']:,.0f} | Cash ₹{d['cash']:,.0f}")
    return "\n".join(lines)


def daily(st, budget, broker=None, sync=False):
    """Bring the portfolio up to the latest close for this budget. Returns (portfolio, dashboard data).

    broker is the last snapshot of the real account (shown on the dashboard). With sync=True it was
    read just now, so the model's positions are corrected to match it.
    """
    cfg = dict(json.loads((ROOT / "config.json").read_text()), budget=float(budget))
    P, nifty, failed = load_market((ROOT / "universe.txt").read_text().split())
    I = indicators(P, nifty, cfg)
    cal = P["close"].index

    # first run starts from cash and only acts on the latest bar
    st = st or new_state(cfg["budget"], str(cal[-2].date()))
    changed = cfg["budget"] != st["budget"]
    st["cash"] += cfg["budget"] - st["budget"]  # a new budget is a deposit or a withdrawal
    st["budget"] = cfg["budget"]
    start = cal.searchsorted(pd.Timestamp(st["last_date"]), side="right")
    run(st, P, I, start, cfg)
    last = day_at(P, I, len(cal) - 1)
    if sync:  # only a fresh snapshot may overrule the model: an old one would undo trades made since
        adopt(st, {h["symbol"]: h for h in broker["holdings"]}, last, cfg)
    if sync or (changed and start == len(cal)):  # holdings or budget changed after the plan was made: plan again
        st["orders"] = [o for o in st["orders"] if o["side"] == "SELL" and o["symbol"] in st["positions"]]
        st["equity"][-1][1] = round(plan_buys(st, last, cfg), 2)
    st["events"], st["equity"] = st["events"][-200:], st["equity"][-2000:]
    data = report(st, P, I, nifty, backtest(P, I, nifty, cfg), failed, cfg, broker)
    return json.loads(json.dumps(st, default=float)), json.loads(json.dumps(data, default=float))
