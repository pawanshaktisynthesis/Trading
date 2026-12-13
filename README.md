# Trading Desk: an AI trading desk for NSE stocks, run from a Claude chat

There is no app and no dashboard. Open this repo in Claude Code and talk to it: Claude reads your Upstox
account, runs the tested rules in this repo, reads the day's news and tells you what to buy, sell or hold and why.
It gives guidance only. It never places orders; you place them in the Upstox app.

```
python desk.py brief --account snapshot.json   # verdict on each holding and the orders for the next open
python desk.py stock TCS RELIANCE              # where a stock stands under the rules
python desk.py macro                           # indices, VIX, crude, gold, rupee, US yields
python desk.py forecast TCS --days 20          # TimesFM's price range (optional, heavy install)
```

`CLAUDE.md` tells Claude how to run the desk and the daily brief. `PLAYBOOKS.md` is its strategy knowledge:
what was tested here, the well-known playbooks, money management and what moves the Indian market.

## The rules

| | |
|---|---|
| Universe | Nifty 500 members with at least Rs 10 crore median daily turnover |
| Rank | The NSE Momentum-index score: 6- and 12-month return divided by volatility, z-scored and averaged |
| Buy | Above its 200-day average and in the top 10% by score, whenever a slot is free and Nifty 50 is above its own 200-day average |
| Size | Equal slices of at least Rs 10,000 (so Rs 50,000 holds 5 stocks), at most 10 stocks, at most 2 per industry |
| Sell | After a close below the 200-day average (checked daily), or at the monthly review if the stock has left the top 25% or the index |
| Timing | Decided on the close, acted on at the next open. A buy is skipped if the stock opens more than 3% higher |

There is no price stop-loss. In testing, a trailing stop cost more than half the return.

## Track record (Dec 2017 to Dec 2026, full Upstox charges)

| Budget | Rules, a year | Worst fall | Nifty 50, a year |
|---|---|---|---|
| Rs 25,000 | 13.8% | -62% | 10.6% |
| Rs 50,000 | 15.7% | -51% | 10.6% |
| Rs 1,00,000 | 16.8% | -49% | 10.6% |
| Rs 5,00,000 | 16.2% | -49% | 10.6% |

Read this before trusting those numbers:

- **It is a rough ride.** It lost 33% in 2018 and 27% in 2025 while Nifty rose, and once waited 33 months for a
  new high. About 36 in 100 trades make money; a few large winners pay for the rest.
- **How it was tested.** A stock counts only while it was in the Nifty 500 (point-in-time membership), so the test
  cannot buy winners in hindsight. Stocks later delisted are missing (13% of 2017's members), which still flatters it.
- **How robust.** Without its 10 best stocks it made 12.1%. Across 10 random halves of the universe it made
  9% to 22% and beat Nifty in 8. With charges doubled it made 13.3%.
- **What failed.** The first version of this bot (hand-picked stock list, trailing stop-loss) showed 15% a year and
  lost 4% a year on this honest test. The rules above come from published momentum research, not from tuning,
  but about 30 variants have now been run on this data, so treat the figures as optimistic.
- **Also tried and rejected.** A market-breadth gate (no new buys when under 40% of the universe is above its
  200-day average) trimmed the worst fall by only 2 to 4 points, and the 50% and 60% versions made the worst
  year worse, so it failed the pass mark set before the test. The deep falls come from stocks already held.
- **The lazy alternative.** A Nifty 200 Momentum 30 index fund follows a similar idea with no effort and no
  short-term tax on its internal trades.

`python research.py` rebuilds the record (`backtest.json`).

## Forecasts

`desk.py forecast` runs Google's TimesFM 2.5 and prints its 10-to-90% price range next to a plain volatility
range. Treat it as a risk gauge. It was tested for prediction (16,632 forecasts of 20-day returns on Nifty 500
members, 48 dates from 2019 to 2026, zero-shot): its ranking of stocks had no relation to what happened (rank
correlation +0.001) and it called the direction right 50.1% of the time, against 51.4% for always saying "up".
Its range held 79% of outcomes, no better than the volatility rule, so it never changes a buy or a sell.
The brief's `tested_record` is the honest base rate: what past trades under these rules did.

## SIP and intraday

- **SIP**: below about Rs 30,000 the rules hold fewer than three stocks, so the desk recommends a monthly
  Nifty 50 index-fund SIP first (`sip_first` in the brief, with what such a SIP did over 1, 3, 5 and 9 years).
- **Intraday**: no trades. Four day-trading playbooks were tested on 463 Nifty 500 stocks over two years of
  hourly bars with Upstox intraday charges of 0.37% a round trip (`python research_intraday.py` rebuilds
  `intraday.json`). Opening-range breakout, gap and go and first-hour strength lose 0.26% to 0.61% a trade.
  The gap-down bounce showed +0.42% a trade, but all of it came from about 25 days when the whole market
  gapped down; on the other days it lost, and entering an hour late lost too.

## Upstox and news

Upstox's official MCP server is **read-only** (holdings, positions, orders, funds), works only inside Claude and
needs a browser login about once a day. Claude reads it at the start of each brief. News comes from Claude's web
search at the time you ask. The rules do not use news: there is no honest way to backtest that here.

## Files

- `desk.py`: the desk's tools (brief, stock, macro, forecast)
- `bot.py`: price download, rules and the engine shared by the backtest and the brief
- `PLAYBOOKS.md`: strategy knowledge and test results; `CLAUDE.md`: how Claude runs the desk
- `config.json`: rule settings and the Upstox charge schedule
- `universe.csv`: today's Nifty 500 with industries and names; `membership.csv`: who was in the index and when
- `backtest.json`: the pre-computed track record; `research.py` rebuilds it
- `intraday.json`: the intraday playbook test; `research_intraday.py` rebuilds it
- `test_bot.py`, `test_desk.py`: checks for charges, fills, exits, membership dates, look-ahead and the brief

Index membership history is from `marketcalls/india-index-pit-universe` (MIT licence); the current list mirrors
NSE's `ind_nifty500list.csv`. Refresh both a few times a year, when NSE reshuffles the index.

## Limits

- Prices come from Yahoo Finance's public chart endpoint (free, unofficial, can break or be wrong on a given day).
  Bars that move more than 40% in a day are ignored as bad data.
- The Upstox charges in `config.json` (Rs 20 brokerage per order, Rs 23.60 demat charge per sale) conflict across
  Upstox's own pages. Check them against a contract note.
- Gains on shares held under a year are taxed at 20%. No figure here is after tax.
- Not investment advice and not from a SEBI-registered adviser. You can lose money.
