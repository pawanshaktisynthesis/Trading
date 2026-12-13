"""Rebuild intraday.json: do the classic intraday playbooks make money on Nifty 500 stocks after charges?

Run by hand: python research_intraday.py. Uses two years of hourly bars from Yahoo (the most it gives).
Every trade is entered and closed inside one day. The rules and the pass mark were fixed before the
first run: a playbook is offered only if it earns more than its charges with t > 3 in both halves.
One more condition was added after that run, and it can only reject: the profit must survive without the
5% of days that had the most signals. The gap-down bounce passed the first mark and failed this one: all of
its profit came from about 25 days when the whole market gapped down; on the other days it lost.
"""
import json
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
import requests

import bot

# Upstox intraday, one round trip on a small order: brokerage 0.1% a side (capped at Rs 20), GST on it,
# STT 0.025% on the sale, exchange and stamp charges, and 0.05% slippage a side
COST = 2 * 0.001 * 1.18 + 0.00025 + 2 * 0.0000307 * 1.18 + 0.00003 + 2 * 0.0005


def hourly(symbol):
    try:
        r = requests.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}.NS",
                         params={"range": "730d", "interval": "1h"}, headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
        res = r.json()["chart"]["result"][0]
        idx = pd.to_datetime(res["timestamp"], unit="s") + pd.Timedelta(hours=5, minutes=30)
        return pd.DataFrame(res["indicators"]["quote"][0], index=idx).dropna()
    except Exception:
        return None


def days(df):
    """One row per day: the open, the first hour, the rest of the day and the close."""
    g = df.groupby(df.index.date)
    first, rest = g.head(1), df[~df.index.isin(g.head(1).index)]
    out = pd.DataFrame({"open": g["open"].first(), "close": g["close"].last(), "bars": g.size(),
                        "h1_high": first["high"].values, "h1_close": first["close"].values})
    out["later_high"] = rest.groupby(rest.index.date)["high"].max().reindex(out.index)
    out["prev_close"] = out["close"].shift(1)
    return out[out["bars"] >= 6].dropna()


def trades(d):
    """Return per playbook the gross return of each trade (bought and sold the same day)."""
    gap, h1 = d["open"] / d["prev_close"] - 1, d["h1_close"] / d["open"] - 1
    return {
        "Opening-range breakout: buy when price passes the first hour's high, sell at the close":
            (d["close"] / d["h1_high"] - 1)[d["later_high"] > d["h1_high"]],
        "Gap and go: buy at the open after a gap up of 2% or more, sell at the close": (d["close"] / d["open"] - 1)[gap >= 0.02],
        "First-hour strength: buy after a first hour up 1% or more, sell at the close": (d["close"] / d["h1_close"] - 1)[h1 >= 0.01],
        "Gap-down bounce: buy at the open after a gap down of 2% or more, sell at the close": (d["close"] / d["open"] - 1)[gap <= -0.02],
    }


def main():
    symbols = list(pd.read_csv(bot.ROOT / "universe.csv")["symbol"])
    with ThreadPoolExecutor(12) as pool:
        got = dict(zip(symbols, pool.map(hourly, symbols)))
    per = {}
    for s, df in got.items():
        if df is not None and len(df) > 1500:
            for name, r in trades(days(df)).items():
                per.setdefault(name, []).append(r)
    out = []
    for name, parts in per.items():
        r = pd.concat(parts).sort_index()
        net = r - COST
        half = len(net) // 2
        t = lambda x: float(x.mean() / x.std() * np.sqrt(len(x)))
        busy = net.groupby(level=0).size()
        calm = net[~net.index.isin(busy[busy >= busy.quantile(0.95)].index)]  # without the days when everything fired at once
        out.append({"playbook": name, "trades": int(len(r)), "win_rate": float((net > 0).mean()), "gross": float(r.mean()),
                    "net": float(net.mean()), "t": t(net), "net_first_half": float(net.iloc[:half].mean()),
                    "net_second_half": float(net.iloc[half:].mean()), "net_calm_days": float(calm.mean()),
                    "passes": bool(net.mean() > 0 and t(net.iloc[:half]) > 3 and t(net.iloc[half:]) > 3 and calm.mean() > 0)})
    dates = pd.concat([pd.concat(p) for p in per.values()]).index
    result = {"from": str(min(dates)), "to": str(max(dates)), "stocks": sum(d is not None and len(d) > 1500 for d in got.values()),
              "cost": COST, "playbooks": out}
    (bot.ROOT / "intraday.json").write_text(json.dumps(result, indent=1))
    for p in out:
        print(f"{p['playbook'][:46]:46s} trades {p['trades']:6d} win {p['win_rate']:.0%} gross {p['gross']:+.3%} net {p['net']:+.3%} "
              f"(t {p['t']:+.1f}) halves {p['net_first_half']:+.3%} / {p['net_second_half']:+.3%} calm days {p['net_calm_days']:+.3%} passes {p['passes']}")
    print(f"{result['stocks']} stocks, {result['from']} to {result['to']}, round-trip cost {COST:.2%}")


if __name__ == "__main__":
    main()
