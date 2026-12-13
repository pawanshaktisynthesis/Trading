"""Rebuild backtest.json: the rules' track record, quoted by the desk.

Run it by hand now and then (it downloads about 880 stocks): python research.py
It tests the live rules on every stock that has been in the Nifty 500 since 2015 and still has
prices, counting a stock only while it was a member. Stocks later delisted are missing, which
still flatters the result a little.
"""
import json

import pandas as pd

import bot

BUDGETS = (25000, 50000, 100000, 500000)


def build(frames, nifty):
    cfg = json.loads((bot.ROOT / "config.json").read_text())
    listed = pd.read_csv(bot.ROOT / "universe.csv")
    P = bot.panels(frames, nifty.index)
    member = bot.membership(nifty.index, list(P["close"].columns))
    out = []
    for budget in BUDGETS:
        c = dict(cfg, budget=budget)
        out.append(bot.backtest(P, bot.indicators(P, nifty, c, member), nifty, c, dict(zip(listed["symbol"], listed["industry"]))))
    return json.loads(json.dumps(out, default=float))


if __name__ == "__main__":
    from concurrent.futures import ThreadPoolExecutor
    symbols = sorted(set(pd.read_csv(bot.ROOT / "membership.csv")["symbol"]))
    with ThreadPoolExecutor(12) as pool:
        got = dict(zip(symbols, pool.map(lambda s: bot.fetch(s + ".NS"), symbols)))
    frames = {s: d for s, d in got.items() if d is not None and len(d) >= 60}
    (bot.ROOT / "backtest.json").write_text(json.dumps(build(frames, bot.fetch("^NSEI")["close"])))
    print(f"backtest.json rebuilt from {len(frames)} of {len(symbols)} stocks")
