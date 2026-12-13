import numpy as np
import pandas as pd

import bot

CFG = {"budget": 100000, "max_positions": 4, "risk_per_trade_pct": 1.0, "atr_stop_mult": 3.0,
       "max_gap_pct": 3.0, "min_turnover_cr": 0, "cost_pct_per_side": 0.15, "dp_charge_per_sell": 16}


def day(date, close, open_=None, low=None, entry=True, risk_on=True, atr=2.0, sma50=0.0):
    s = lambda v: pd.Series({"AAA": float(v)})
    return {"date": date, "risk_on": risk_on, "open": s(open_ or close), "low": s(low or close), "close": s(close),
            "atr": s(atr), "sma50": s(sma50), "entry": pd.Series({"AAA": entry}), "mom": s(0.5)}


def test_signal_on_close_fills_next_open_and_respects_budget():
    st = bot.new_state(100000)
    bot.step(st, day("d1", 100), CFG)
    assert st["positions"] == {} and st["cash"] == 100000  # nothing bought on the signal day
    (o,) = st["orders"]
    assert o["stop"] == 94.0                      # 100 - 3 x ATR
    assert o["qty"] == 166                        # 1% of 1L = 1000 risk / 6 per share (cap would allow 250)
    bot.step(st, day("d2", 102, open_=101, entry=False), CFG)
    p = st["positions"]["AAA"]
    assert p["entry"] == 101 and p["qty"] == 166
    assert np.isclose(st["cash"], 100000 - 166 * 101 * 1.0015)
    assert p["stop"] == 96.0                      # trailed up to 102 - 6


def test_stop_loss_gap_down_exits_at_open_with_costs():
    st = bot.new_state(100000)
    bot.step(st, day("d1", 100), CFG)
    bot.step(st, day("d2", 100, entry=False), CFG)
    bot.step(st, day("d3", 88, open_=90, low=87, entry=False), CFG)  # gaps through the 94 stop
    assert st["positions"] == {}
    (t,) = st["trades"]
    assert t["exit"] == 90 and t["reason"] == "stop-loss hit"
    assert np.isclose(t["pnl"], 166 * 90 * 0.9985 - 16 - 166 * 100 * 1.0015)
    assert np.isclose(st["cash"], 100000 + t["pnl"])


def test_no_buys_when_market_is_weak_gap_is_too_big_or_stock_is_unaffordable():
    st = bot.new_state(100000)
    bot.step(st, day("d1", 100, risk_on=False), CFG)
    assert st["orders"] == []
    bot.step(st, day("d2", 100), CFG)
    bot.step(st, day("d3", 105, open_=104, entry=False), CFG)  # opened 4% above the signal close
    assert st["positions"] == {} and st["events"][-1]["type"] == "SKIPPED"
    small = bot.new_state(1000)
    bot.step(small, day("d1", 5000, atr=50), CFG)  # one share costs 5x the whole budget
    assert small["orders"] == []


def test_trend_exit_sells_at_next_open():
    st = bot.new_state(100000)
    bot.step(st, day("d1", 100), CFG)
    bot.step(st, day("d2", 100, entry=False), CFG)
    bot.step(st, day("d3", 98, entry=False, sma50=99), CFG)
    assert [o["side"] for o in st["orders"]] == ["SELL"] and "AAA" in st["positions"]
    bot.step(st, day("d4", 97, entry=False, sma50=99), CFG)
    assert st["positions"] == {} and st["trades"][0]["exit"] == 97


def test_indicators_do_not_look_ahead():
    idx = pd.bdate_range("2020-01-01", periods=400)
    rng = np.random.default_rng(0)
    c = pd.DataFrame({"AAA": 100 * np.exp(np.cumsum(rng.normal(0.002, 0.01, 400)))}, index=idx)
    P = {"open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": c * 0 + 1e6}
    full = bot.indicators(P, c["AAA"], CFG)
    cut = bot.indicators({k: v.iloc[:300] for k, v in P.items()}, c["AAA"].iloc[:300], CFG)
    for k in full:
        pd.testing.assert_series_equal(full[k].iloc[299], cut[k].iloc[299]) if isinstance(full[k], pd.DataFrame) \
            else np.testing.assert_equal(full[k].iloc[299], cut[k].iloc[299])
    st = bot.run(bot.new_state(100000), P, full, 220, CFG)
    assert len(st["equity"]) == 180 and st["positions"]  # steady uptrend gets bought and held



def test_adopting_broker_holdings_corrects_positions_and_cash():
    st = bot.new_state(100000)
    bot.step(st, day("d1", 100), CFG)
    bot.step(st, day("d2", 100, entry=False), CFG)          # model: bought 166 @ 100
    cash = st["cash"]
    d = day("d2", 100, entry=False)
    bot.adopt(st, {"AAA": {"qty": 100, "avg_price": 101.0}, "ZZZ": {"qty": 5, "avg_price": 10.0}}, d, CFG)
    p = st["positions"]["AAA"]
    assert p["qty"] == 100 and p["entry"] == 101.0 and p["stop"] == 94.0   # keeps its stop
    assert np.isclose(st["cash"], cash + 166 * 100 - 100 * 101.0)          # paid less than the model assumed
    assert "ZZZ" not in st["positions"]                                    # not a stock the bot trades
    bot.adopt(st, {}, d, CFG)                                              # broker shows nothing held
    assert st["positions"] == {} and np.isclose(st["cash"], cash + 166 * 100)


def test_bad_ticks_are_blanked_and_never_produce_a_stop_below_half_the_price():
    idx = pd.bdate_range("2020-01-01", periods=6)
    c = pd.DataFrame({"AAA": [100, 101, 1010, 102, 103, 50.0]}, index=idx)   # one 10x print, then a real halving
    cleaned = bot.clean({"close": c, "open": c.copy()})
    assert cleaned["close"]["AAA"].isna().tolist() == [False, False, True, True, False, True]
    assert cleaned["open"]["AAA"].isna().tolist() == cleaned["close"]["AAA"].isna().tolist()
    st = bot.new_state(100000)
    bot.step(st, day("d1", 100, atr=40), CFG)   # ATR polluted by a bad tick: 3 x ATR is more than the price
    assert st["orders"] == []
