import numpy as np
import pandas as pd

import bot

CFG = {"budget": 100000, "max_positions": 4, "min_position_value": 10000, "max_gap_pct": 3.0, "min_turnover_cr": 0,
       "buy_top_pct": 10, "hold_top_pct": 25, "max_per_industry": 2, "brokerage_per_order": 20, "stt_pct": 0.1,
       "stamp_pct": 0.015, "exchange_pct": 0.0032, "slippage_pct": 0.05, "dp_charge_per_sell": 23.6}


def day(date, close, open_=None, entry=True, keep=True, risk_on=True, sma200=0.0, review=False, symbols=("AAA",), industry=None):
    s = lambda v: pd.Series({k: float(v) for k in symbols})
    return {"date": date, "risk_on": risk_on, "review": review, "open": s(open_ or close), "close": s(close),
            "sma200": s(sma200), "entry": pd.Series({k: entry for k in symbols}), "keep": pd.Series({k: keep for k in symbols}),
            "score": pd.Series({k: 2.0 - i for i, k in enumerate(symbols)}), "pct_rank": s(0.97), "industry": industry or {}}


def test_charges_follow_the_upstox_schedule():
    # Rs 10,000 sale: brokerage 20, STT + exchange + slippage 15.32, GST on brokerage and exchange 3.66, demat 23.60
    assert np.isclose(bot.charges(10000, "SELL", CFG), 20 + 15.32 + 0.18 * 20.32 + 23.6)
    assert np.isclose(bot.charges(10000, "BUY", CFG), 20 + 16.82 + 0.18 * 20.32)      # stamp duty instead of demat
    assert bot.charges(500, "BUY", CFG) < 20                                           # brokerage is capped at 2.5%


def test_signal_on_close_fills_next_open_in_equal_slices():
    st = bot.new_state(100000)
    bot.step(st, day("d1", 100), CFG)
    assert st["positions"] == {} and st["cash"] == 100000  # nothing bought on the signal day
    (o,) = st["orders"]
    assert o["qty"] == 250                        # 4 slots of Rs 25,000
    bot.step(st, day("d2", 102, open_=101, entry=False), CFG)
    p = st["positions"]["AAA"]
    assert p["entry"] == 101 and p["qty"] == 250
    assert np.isclose(st["cash"], 100000 - 250 * 101 - bot.charges(250 * 101, "BUY", CFG))
    assert np.isclose(st["equity"][-1][1], st["cash"] + 250 * 102, atol=0.01)


def test_trend_exit_is_daily_and_books_both_sets_of_charges():
    st = bot.new_state(100000)
    bot.step(st, day("d1", 100), CFG)
    bot.step(st, day("d2", 100, entry=False), CFG)
    bot.step(st, day("d3", 98, entry=False, sma200=99), CFG)
    assert [o["side"] for o in st["orders"]] == ["SELL"] and "AAA" in st["positions"]
    bot.step(st, day("d4", 97, entry=False, sma200=99), CFG)
    (t,) = st["trades"]
    fees = bot.charges(250 * 100, "BUY", CFG) + bot.charges(250 * 97, "SELL", CFG)
    assert st["positions"] == {} and t["exit"] == 97 and np.isclose(t["pnl"], 250 * -3 - fees, atol=0.01)
    assert np.isclose(st["cash"], 100000 + t["pnl"], atol=0.01) and np.isclose(st["fees"], fees, atol=0.01)
    assert np.isclose(t["ret"], t["pnl"] / 25000, atol=1e-4)


def test_rank_exit_waits_for_the_monthly_review():
    st = bot.new_state(100000)
    bot.step(st, day("d1", 100), CFG)
    bot.step(st, day("d2", 100, entry=False), CFG)
    bot.step(st, day("d3", 101, entry=False, keep=False), CFG)
    assert st["orders"] == []                                      # weak rank, but not a review day
    bot.step(st, day("d4", 101, entry=False, keep=False, review=True), CFG)
    assert [(o["side"], o["reason"]) for o in st["orders"]] == [("SELL", "no longer among the strongest stocks")]


def test_no_buys_when_market_is_weak_gap_is_too_big_or_position_too_small():
    st = bot.new_state(100000)
    bot.step(st, day("d1", 100, risk_on=False), CFG)
    assert st["orders"] == []
    bot.step(st, day("d2", 100), CFG)
    bot.step(st, day("d3", 105, open_=104, entry=False), CFG)  # opened 4% above the signal close
    assert st["positions"] == {} and st["events"][-1]["type"] == "SKIPPED"
    small = bot.new_state(3000)
    bot.step(small, day("d1", 100), CFG)                       # Rs 3,000 would lose over 2% to fixed charges
    assert small["orders"] == []
    assert bot.slots_for(48000, CFG) == 4 and bot.slots_for(9000, CFG) == 1 and bot.slots_for(900000, CFG) == 4


def test_at_most_two_stocks_from_one_industry():
    st = bot.new_state(100000)
    names = ("AAA", "BBB", "CCC", "DDD")
    bot.step(st, day("d1", 100, symbols=names, industry={"AAA": "Banks", "BBB": "Banks", "CCC": "Banks", "DDD": "IT"}), CFG)
    assert [o["symbol"] for o in st["orders"]] == ["AAA", "BBB", "DDD"]


def test_adopting_broker_holdings_corrects_positions_and_cash():
    st = bot.new_state(100000)
    bot.step(st, day("d1", 100), CFG)
    bot.step(st, day("d2", 100, entry=False), CFG)          # model: bought 250 @ 100
    cash = st["cash"]
    d = day("d2", 100, entry=False)
    d["close"]["ZZZ"] = 10.0
    bot.adopt(st, {"AAA": {"qty": 100, "avg_price": 101.0}, "ZZZ": {"qty": 5, "avg_price": 10.0}}, d, CFG)
    p = st["positions"]["AAA"]
    assert p["qty"] == 100 and p["entry"] == 101.0
    assert np.isclose(st["cash"], cash + 250 * 100 - 100 * 101.0)          # paid less than the model assumed
    assert "ZZZ" not in st["positions"]                                    # owned before the bot: not its business
    st["orders"].append({"side": "BUY", "symbol": "ZZZ", "qty": 9, "ref": 10.0})
    bot.adopt(st, {"AAA": {"qty": 100, "avg_price": 101.0}, "ZZZ": {"qty": 5, "avg_price": 10.0}}, d, CFG)
    assert st["positions"]["ZZZ"]["qty"] == 5                              # the bot asked for it and the broker shows it
    del st["positions"]["ZZZ"]
    st["cash"] += 50
    st["orders"].clear()
    bot.adopt(st, {}, d, CFG)                                              # broker shows nothing held
    assert st["positions"] == {} and np.isclose(st["cash"], cash + 250 * 100)


def test_bad_ticks_are_blanked():
    idx = pd.bdate_range("2020-01-01", periods=6)
    c = pd.DataFrame({"AAA": [100, 101, 1010, 102, 103, 50.0]}, index=idx)   # one 10x print, then a real halving
    cleaned = bot.clean({"close": c, "open": c.copy()})
    assert cleaned["close"]["AAA"].isna().tolist() == [False, False, True, True, False, True]
    assert cleaned["open"]["AAA"].isna().tolist() == cleaned["close"]["AAA"].isna().tolist()


def test_membership_is_as_of_each_date(tmp_path, monkeypatch):
    (tmp_path / "membership.csv").write_text("symbol,start,end\nAAA,2020-01-06,2020-01-09\nAAA,2020-01-13,\nBBB,2019-01-01,\n")
    monkeypatch.setattr(bot, "ROOT", tmp_path)
    m = bot.membership(pd.bdate_range("2020-01-01", periods=10), ["AAA", "BBB", "CCC"])
    assert m["AAA"].tolist() == [False, False, False, True, True, True, False, False, True, True]   # out on the end date itself
    assert m["BBB"].all() and not m["CCC"].any()


def test_indicators_do_not_look_ahead_and_winners_get_bought():
    idx = pd.bdate_range("2020-01-01", periods=420)
    rng = np.random.default_rng(0)
    c = pd.DataFrame({f"S{i}": 100 * np.exp(np.cumsum(rng.normal(0.0005 * i, 0.012, 420))) for i in range(12)}, index=idx)
    P = {"open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": c * 0 + 1e7}
    full = bot.indicators(P, c["S11"], CFG)
    cut = bot.indicators({k: v.iloc[:330] for k, v in P.items()}, c["S11"].iloc[:330], CFG)
    for k in full:
        a, b = full[k].iloc[329], cut[k].iloc[329]
        pd.testing.assert_series_equal(a, b) if isinstance(a, pd.Series) else np.testing.assert_equal(a, b)
    st = bot.run(bot.new_state(100000), P, full, 260, CFG)
    assert len(st["equity"]) == 160 and st["positions"]
    inv = sum(p["qty"] * p["last"] for p in st["positions"].values())
    assert np.isclose(st["cash"] + inv, st["equity"][-1][1], atol=0.01)


def test_a_leftover_too_small_to_be_a_position_does_not_block_a_slot():
    st = bot.new_state(12000)                                  # one slot
    st["positions"]["OLD"] = {"qty": 2, "entry": 300.0, "entry_date": "d0", "last": 400.0, "buy_fee": 0.0}   # Rs 800
    d = day("d1", 100)
    d["close"]["OLD"], d["sma200"]["OLD"] = 400.0, 0.0
    bot.step(st, d, CFG)
    assert [o["symbol"] for o in st["orders"]] == ["AAA"]


def test_sip_return_matches_a_known_growth_rate():
    idx = pd.bdate_range("2015-01-01", "2026-12-11")
    months = (idx.year - 2015) * 12 + idx.month - 1
    steady = pd.Series(100 * 1.01 ** months, index=idx)             # exactly 1% a month
    for row in bot.sip(steady):
        assert abs(row["xirr"] - (1.01 ** 12 - 1)) < 0.01 and row["value"] > row["invested"] and row["worst"] >= 0
    flat = bot.sip(pd.Series(100.0, index=idx))
    assert [r["years"] for r in flat] == [1, 3, 5, 9]
    assert all(abs(r["xirr"]) < 0.001 and r["value"] == r["invested"] for r in flat)
    assert bot.sip(pd.Series(100.0, index=idx[-300:])) == bot.sip(pd.Series(100.0, index=idx))[:1]   # short history: short spans only


def test_headlines_are_read_from_the_feed_newest_first_and_a_broken_feed_gives_none(monkeypatch):
    feed = b"""<rss><channel><title>x</title>
      <item><title>Old story - Mint</title><link>https://n.test/a</link><pubDate>Mon, 07 Dec 2026 04:00:00 GMT</pubDate><source url="https://mint.test">Mint</source></item>
      <item><title>Laurus Labs wins order - The Hindu</title><link>https://n.test/b</link><pubDate>Fri, 11 Dec 2026 10:30:00 GMT</pubDate><source url="https://h.test">The Hindu</source></item>
    </channel></rss>"""
    reply = type("R", (), {"content": feed, "raise_for_status": lambda self: None})()
    monkeypatch.setattr(bot.requests, "get", lambda *a, **k: reply)
    got = bot.headlines('"Laurus Labs" stock', 1)
    assert got == [{"title": "Laurus Labs wins order", "source": "The Hindu", "link": "https://n.test/b", "date": "2026-12-11"}]
    assert bot.news({"LAURUSLABS": "Laurus Labs"})["stocks"]["LAURUSLABS"][0]["source"] == "The Hindu"
    reply.content = b"<html>blocked"
    assert bot.headlines("anything") == [] and bot.news({"X": "X"}) == {"market": [], "stocks": {}}
