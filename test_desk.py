import numpy as np
import pandas as pd

import bot
import desk


def test_brief_judges_holdings_by_the_rules_and_plans_buys_from_cash(monkeypatch):
    idx = pd.bdate_range("2020-01-01", periods=400)
    drift = {"UP1": 0.002, "UP2": 0.0015, "FLAT": 0.0, "DOWN": -0.002}
    c = pd.DataFrame({s: 100 * np.exp(np.arange(400) * d) for s, d in drift.items()}, index=idx)
    P = {"open": c, "high": c, "low": c, "close": c, "volume": c * 0 + 1e7}
    cfg = dict(bot.json.loads((bot.ROOT / "config.json").read_text()), buy_top_pct=50)
    listed = pd.DataFrame({"symbol": list(drift), "industry": ["A", "B", "C", "D"], "name": list(drift)})
    nifty = c["UP1"]
    monkeypatch.setattr(desk, "market", lambda: (cfg, listed, P, nifty, bot.indicators(P, nifty, cfg), []))

    holdings = [{"symbol": "DOWN", "qty": 10, "avg_price": 90.0}, {"symbol": "GOLDETF", "qty": 5, "avg_price": 100.0}]
    r = desk.brief(holdings, 40000)
    verdict = {h["symbol"]: h["verdict"] for h in r["holdings"]}
    assert verdict["DOWN"].startswith("SELL at the next open: closed below its 200-day average")
    assert verdict["GOLDETF"].startswith("Outside the rules")
    assert [o["symbol"] for o in r["sells"]] == ["DOWN"] and [o["symbol"] for o in r["buys"]] == ["UP1", "UP2"]
    assert all(o["amount"] <= r["equity"] / r["slots"] and o["skip_if_opens_above"] > o["ref"] for o in r["buys"])
    kept = desk.brief(holdings, 40000, sip=["DOWN"])                       # a SIP stock is not sold for falling under its average
    assert kept["sells"] == [] and kept["holdings"][0]["verdict"].startswith("SIP holding")
    assert desk.brief([], 2000)["buys"] == [] and "under the 5000 needed" in desk.brief([], 2000)["why_no_buys"]

    said = {s["symbol"]: s["verdict"] for s in desk.stock(["up1", "DOWN.NS"])["stocks"]}
    assert said["UP1"].startswith("Buy candidate") and said["DOWN"].startswith("Not a buy: below its 200-day average")
