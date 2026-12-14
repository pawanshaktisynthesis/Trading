"""The trading desk's tools. Claude runs them from the chat; they also work by hand.

  python desk.py brief --account account.json [--cash 50000]   what the rules say to do at the next open
  python desk.py stock TCS RELIANCE                            where a stock stands under the rules
  python desk.py macro                                         indices, volatility, crude, gold, the rupee and US yields
  python desk.py forecast TCS --days 20                        TimesFM's range for a stock (needs torch and timesfm)

account.json is the Upstox snapshot: {"cash": 0, "holdings": [{"symbol", "qty", "avg_price"}], "sip": ["NTPC"]}.
"sip" (optional) lists stocks bought on a monthly schedule: the momentum rules leave them alone. Keep the file outside the repo.
Everything prints JSON. Nothing here places an order.
"""
import argparse
import datetime as dt
import json
import os
import pickle
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

import bot

# what the test on 16,632 forecasts found (README, "Forecasts"); printed with every forecast so it is never read as a prediction
TIMESFM_RECORD = ("Tested on 16,632 20-day forecasts of Nifty 500 stocks (2019-2026): direction right 50.1% of the time against "
                  "51.4% for always saying up, no skill at ranking stocks (rank correlation +0.001), and its 10-90% range held "
                  "79% of outcomes against 82% for the plain volatility range below. Use the range as a risk gauge, not a call.")


def market():
    """Prices and indicators for today's Nifty 500, downloaded once an hour (about 500 requests)."""
    cache = Path(tempfile.gettempdir()) / f"desk-{dt.datetime.now(bot.IST):%Y%m%d%H}.pkl"
    if cache.exists():
        return pickle.loads(cache.read_bytes())
    cfg = json.loads((bot.ROOT / "config.json").read_text())
    listed = pd.read_csv(bot.ROOT / "universe.csv")
    P, nifty, failed = bot.load_market(list(listed["symbol"]))
    I = bot.indicators(P, nifty, cfg, bot.membership(nifty.index, list(P["close"].columns)))
    cache.write_bytes(pickle.dumps((cfg, listed, P, nifty, I, failed)))
    return cfg, listed, P, nifty, I, failed


def brief(holdings, cash, sip=()):
    """Run the tested rules on the real account: a verdict on each holding and the orders for the next open."""
    cfg, listed, P, nifty, I, failed = market()
    day = bot.day_at(P, I, len(P["close"]) - 1, dict(zip(listed["symbol"], listed["industry"])))
    st = bot.new_state(cash, day["date"])
    for h in holdings:  # the rules only judge stocks they rank; an ETF or a stock outside the index is the user's call
        if h["symbol"] not in sip and day["close"].get(h["symbol"], np.nan) > 0:
            st["positions"][h["symbol"]] = {"qty": int(h["qty"]), "entry": float(h["avg_price"]), "entry_date": None,
                                            "last": day["close"][h["symbol"]], "buy_fee": 0.0}
    bot.step(st, day, cfg)  # the same step the backtest takes: queue exits, then fill free slots
    equity, selling = st["equity"][-1][1], {o["symbol"]: o["reason"] for o in st["orders"] if o["side"] == "SELL"}

    held = []
    for h in holdings:
        s, row = h["symbol"], {"symbol": h["symbol"], "qty": int(h["qty"]), "avg_price": float(h["avg_price"])}
        if s not in st["positions"]:
            held.append(dict(row, verdict="SIP holding: bought on a schedule, so the momentum rules do not judge it. Keep the instalments going." if s in sip
                             else "Outside the rules: not a Nifty 500 stock the desk has prices for. Your call."))
            continue
        close, sma, rank = day["close"][s], day["sma200"][s], day["pct_rank"].get(s, np.nan)
        verdict = f"SELL at the next open: {selling[s]}" if s in selling else \
            f"HOLD for now, but it is no longer in the strongest quarter: the rules sell it at the month's first session unless it recovers. Trend exit below {sma:.2f}" \
            if not day["keep"].get(s, False) else f"HOLD while it closes above {sma:.2f}"
        held.append(dict(row, last=round(close, 2), pnl=round((close - row["avg_price"]) * row["qty"]), exit_below=round(sma, 2),
                         stronger_than_pct=None if np.isnan(rank) else round(rank * 100), verdict=verdict))

    buys = [dict(o, amount=round(o["qty"] * o["ref"]), skip_if_opens_above=round(o["ref"] * (1 + cfg["max_gap_pct"] / 100), 2))
            for o in st["orders"] if o["side"] == "BUY"]
    slots, min_buy = bot.slots_for(equity, cfg), cfg["min_position_value"] / 2
    why_none = None if buys else "Nifty 50 is below its 200-day average: the rules wait in cash." if not day["risk_on"] else \
        f"Cash of {cash:.0f} is under the {min_buy:.0f} needed to open a position: fixed charges of about Rs 70 a round trip make anything smaller a losing trade." \
        if cash < min_buy else "All slots are in use, or no stock passes the rules at a price that fits a slot."
    queue = day["score"][day["entry"]].drop([o["symbol"] for o in st["orders"]] + list(st["positions"]), errors="ignore").nlargest(8)
    records = json.loads((bot.ROOT / "backtest.json").read_text())
    record = min(records, key=lambda r: abs(np.log(r["start"] / max(equity, 1))))  # the tested budget nearest this account
    return {
        "as_of_close": day["date"], "act_at": "the next market open, 9:15 am IST",
        "market": {"uptrend": day["risk_on"], "nifty": round(nifty.iloc[-1], 1), "nifty_200dma": round(nifty.rolling(200).mean().iloc[-1], 1)},
        "cash": cash, "equity": equity, "slots": slots, "holdings": held,
        "sells": [o for o in st["orders"] if o["side"] == "SELL"], "buys": buys, "why_no_buys": why_none,
        "next_in_line": [{"symbol": s, "close": round(day["close"][s], 2), "stronger_than_pct": round(day["pct_rank"][s] * 100)} for s in queue.index],
        "sip_first": slots < 3,  # too few stocks to spread the risk: an index SIP comes before stock picking
        "sip_on_nifty_per_1000_a_month": bot.sip(nifty),
        "tested_record": {k: record[k] for k in ("start", "from", "to", "cagr", "max_dd", "nifty_cagr", "nifty_dd", "trades", "win_rate", "months_underwater", "outcomes")},
        "stocks_without_prices_today": len(failed),
    }


def stock(symbols):
    """Where each stock stands: trend, rank and what the rules would do with it."""
    cfg, listed, P, nifty, I, _ = market()
    about, close_all, out = listed.set_index("symbol"), P["close"], []
    for s in (x.upper().removesuffix(".NS") for x in symbols):
        if s in close_all.columns:
            c = close_all[s].dropna()
        else:  # not in today's Nifty 500: trend only, the rules do not rank it
            df = bot.fetch(s + ".NS")
            if df is None:
                out.append({"symbol": s, "verdict": "No prices found. Check the NSE symbol."})
                continue
            c = df["close"]
        sma, gain = c.rolling(200).mean().iloc[-1], lambda n: round(c.iloc[-1] / c.iloc[-n - 1] - 1, 4) if len(c) > n else None
        row = {"symbol": s, "close": round(c.iloc[-1], 2), "dma200": round(sma, 2), "above_200dma": bool(c.iloc[-1] > sma),
               "return_1m": gain(21), "return_6m": gain(126), "return_12m": gain(252)}
        rank = I["score"].iloc[-1].rank(pct=True).get(s, np.nan)
        if s not in close_all.columns:
            row["verdict"] = "Not in the Nifty 500, so the rules do not rank or buy it."
        elif np.isnan(rank):
            row["verdict"] = "Not ranked: too little daily trading or too short a history for the rules."
        else:
            need = 100 - cfg["buy_top_pct"]
            row.update(name=about["name"][s], industry=about["industry"][s], stronger_than_pct=round(rank * 100),
                       verdict=f"Buy candidate: above its 200-day average and in the strongest {cfg['buy_top_pct']}%." if I["entry"].iloc[-1][s]
                       else "Not a buy: below its 200-day average. A holder would be told to sell." if not row["above_200dma"]
                       else f"Not a buy: stronger than {rank:.0%} of the universe, the rules need {need}%. "
                            + ("A holder keeps it." if I["keep"].iloc[-1][s] else "A holder would sell it at the monthly review."))
        out.append(row)
    return {"as_of_close": str(close_all.index[-1].date()), "market_uptrend": bool(I["risk_on"].iloc[-1]), "stocks": out}


MACRO = {"Nifty 50": "^NSEI", "Nifty Bank": "^NSEBANK", "India VIX": "^INDIAVIX", "S&P 500": "^GSPC", "Nasdaq": "^IXIC",
         "Brent crude (USD)": "BZ=F", "Gold (USD)": "GC=F", "USD/INR": "INR=X", "US 10-year yield (%)": "^TNX"}


def macro():
    """The numbers behind the day's market story, so the brief quotes prices instead of headlines."""
    out = {}
    for name, symbol in MACRO.items():
        df = bot.fetch(symbol)
        if df is None or len(df) < 30:
            out[name] = "unavailable"
            continue
        c = df["close"]
        out[name] = {"last": round(c.iloc[-1], 2), "date": str(c.index[-1].date()), "change_1d": round(c.iloc[-1] / c.iloc[-2] - 1, 4),
                     "change_1m": round(c.iloc[-1] / c.iloc[-22] - 1, 4), "above_200dma": bool(c.iloc[-1] > c.rolling(200).mean().iloc[-1])}
    return out


def forecast(symbols, days=20):
    """TimesFM 2.5's price range for each stock, next to the plain volatility range it failed to beat."""
    os.environ.setdefault("HF_HUB_DISABLE_XET", "1")  # plain HTTPS download: the xet storage host is often blocked
    import timesfm  # heavy and optional: pip install torch "timesfm @ git+https://github.com/google-research/timesfm"
    from huggingface_hub import snapshot_download
    model = timesfm.TimesFM_2p5_200M_torch(torch_compile=False)
    model.load_checkpoint(snapshot_download("google/timesfm-2.5-200m-pytorch"))
    model.compile(timesfm.ForecastConfig(max_context=512, max_horizon=64, normalize_inputs=True, use_continuous_quantile_head=True,
                                         fix_quantile_crossing=True, per_core_batch_size=8))
    days, out = min(days, 60), []
    for s in (x.upper().removesuffix(".NS") for x in symbols):
        df = bot.fetch(s + ".NS")
        if df is None or len(df) < 300:
            out.append({"symbol": s, "error": "Not enough price history."})
            continue
        c = df["close"]
        _, q = model.forecast(horizon=days, inputs=[np.log(c.iloc[-512:].values).astype(np.float32)])
        level = lambda k: round(float(np.exp(q[0, days - 1, k])), 2)  # q holds the mean, then the 10th to 90th percentiles
        swing = 1.2816 * c.pct_change().iloc[-252:].std() * np.sqrt(days)
        out.append({"symbol": s, "close": round(c.iloc[-1], 2), "timesfm": {"p10": level(1), "median": level(5), "p90": level(9)},
                    "volatility_range": {"p10": round(c.iloc[-1] * (1 - swing), 2), "p90": round(c.iloc[-1] * (1 + swing), 2)}})
    return {"horizon_trading_days": days, "forecasts": out, "how_much_to_trust_it": TIMESFM_RECORD}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("brief")
    b.add_argument("--account", help="Upstox snapshot JSON; without it the desk plans from cash alone")
    b.add_argument("--cash", type=float, help="money to plan new buys with; default is the snapshot's cash")
    sub.add_parser("stock").add_argument("symbols", nargs="+")
    sub.add_parser("macro")
    f = sub.add_parser("forecast")
    f.add_argument("symbols", nargs="+")
    f.add_argument("--days", type=int, default=20)
    a = ap.parse_args()
    if a.cmd == "brief":
        account = json.loads(Path(a.account).read_text()) if a.account else {"cash": 0, "holdings": []}
        result = brief(account["holdings"], float(account["cash"] if a.cash is None else a.cash), account.get("sip", ()))
    else:
        result = macro() if a.cmd == "macro" else stock(a.symbols) if a.cmd == "stock" else forecast(a.symbols, a.days)
    print(json.dumps(result, indent=1, default=float, ensure_ascii=False))
