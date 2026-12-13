# Trading Desk: momentum signals for NSE stocks

A rule-based bot for Indian stocks. After each close it checks the Nifty 500, decides what to buy and
sell at the next open **for the budget you give it**, and shows it on a private dashboard.
It gives signals only. It never places orders; you place them in your broker app.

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

| Budget | Bot, a year | Worst fall | Nifty 50, a year |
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

## How it runs

It is one small web app on Vercel:

- `public/index.html` is the dashboard (Today, Holdings, Record, Settings).
- `app.py` is the server: it checks the password, saves the budget, and runs the bot.
- Vercel Cron calls `/api/cron` at 18:00 IST on weekdays (protected by `CRON_SECRET`), which is the daily run.
- The portfolio is kept in a private Vercel Blob store. Nothing personal is in this repository.

**Budget:** set it in the dashboard under Settings and change it whenever you like. Raising it is a deposit and
adds slots; lowering it is a withdrawal, and if that is more than the free cash the dashboard says how much to sell.
Upstox takes about Rs 70 in fixed charges per round trip, so below Rs 25,000 the bot holds one or two stocks.

**Password:** the `DASHBOARD_PASSWORD` environment variable on the Vercel project (redeploy after changing it).
Five wrong attempts from one address lock that address out for 15 minutes.

**Telegram (optional):** add `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` to get the daily message on your phone.

Run it on your own machine: `pip install -r requirements.txt pytest && flask run` serves the API (the portfolio
then lives in `.data/`). Tests: `pytest`.

## Forecasts

Each buy shows a likely range ("8 in 10 ended between ..."). It is the spread of what past trades under these
rules did, scaled to the amount of that order. It is a base rate for the rule, not a prediction for the stock.
No model here predicts an individual stock's return. Google's TimesFM 2.5 was tested for that job (16,632
forecasts of 20-day returns on Nifty 500 members, 48 dates from 2019 to 2026, zero-shot): its ranking of stocks
had no relation to what happened (rank correlation +0.001) and it called the direction right 50.1% of the time,
against 51.4% for always saying "up". Its 10-to-90% range held 79% of outcomes, no better than a plain
volatility rule, so it was not added.

## Three tracks

The dashboard keeps three kinds of investing apart:

- **Long term**: the momentum rules above. Stocks held for months; orders for the next open.
- **SIP**: a fixed monthly amount into a Nifty 50 index fund, outside the bot's budget. The bot recommends it
  first when the budget buys fewer than three stocks (under ₹30,000), and alongside otherwise. The tab shows
  what a SIP on the real index did over 1, 3, 5 and 9 years (price index: no dividends, no fund fee).
- **Intraday**: no trades. Four day-trading playbooks were tested on 463 Nifty 500 stocks over two years of
  hourly bars with Upstox intraday charges of 0.37% a round trip (`python research_intraday.py` rebuilds
  `intraday.json`). Opening-range breakout, gap and go and first-hour strength lose 0.26% to 0.61% a trade.
  The gap-down bounce showed +0.42% a trade, but all of it came from about 25 days when the whole market
  gapped down; on the other days it lost, and entering an hour late lost too. Today's index members only,
  fills assumed at the hourly open, so even these figures flatter. The bot also reads prices once a day,
  so an intraday playbook would need a live feed before it could be offered.

## News and the chat

- **News.** Each daily run fetches the week's headlines for the stocks in your orders and holdings, and for the
  market, from Google News' public RSS feed (no key). They are shown under the orders as a check before you
  place anything. The rules do not use news: there is no honest way to backtest that here.
- **Ask.** A chat tab answers questions about the report: why a stock is or is not being bought (it sees every
  stock's rank), what to do tomorrow, what the headlines say. It calls Claude Opus 5.5 through Vercel AI Gateway
  with the project's own short-lived token, so there is no API key to manage; usage is billed to the Vercel
  team's AI Gateway credits. The model is sent the bot's rules and report. The Upstox snapshot (funds, shares the
  bot does not manage) is left out. Limited to 40 questions a day. To use a cheaper model change `CHAT_MODEL`
  in `app.py`.

## Upstox

Orders stay manual in the Upstox app: Upstox's official MCP server is **read-only** (holdings, positions,
orders, funds), works only inside Claude, and needs a browser login once a day.

Ask Claude to "sync Upstox" and it reads your real funds and holdings and posts them to the app. The bot then
corrects the quantities of shares it told you to buy, and the dashboard warns when your available funds are
less than the cash the bot is planning with. Shares you owned before are left alone. Steps for Claude are in `CLAUDE.md`.

## Files

- `bot.py`: price download, rules, engine (the same engine runs the backtest and the live portfolio)
- `app.py`: web server (dashboard API, password gate, budget, daily run, Upstox sync, chat)
- `public/index.html`: the dashboard
- `config.json`: rule settings and the Upstox charge schedule (the budget is set in the dashboard)
- `universe.csv`: today's Nifty 500 with industries; `membership.csv`: who was in the index and when
- `backtest.json`: the pre-computed track record; `research.py` rebuilds it
- `intraday.json`: the intraday playbook test; `research_intraday.py` rebuilds it
- `vercel.json`: daily schedule and function settings
- `test_bot.py`, `test_app.py`: checks for charges, fills, exits, membership dates, look-ahead, budget, password and sync

Index membership history is from `marketcalls/india-index-pit-universe` (MIT licence); the current list mirrors
NSE's `ind_nifty500list.csv`. Refresh both a few times a year, when NSE reshuffles the index.

## Limits

- Prices come from Yahoo Finance's public chart endpoint (free, unofficial, can break or be wrong on a given day).
  Bars that move more than 40% in a day are ignored as bad data.
- The Upstox charges in `config.json` (Rs 20 brokerage per order, Rs 23.60 demat charge per sale) conflict across
  Upstox's own pages. Check them against a contract note.
- Gains on shares held under a year are taxed at 20%. No figure here is after tax.
- Not investment advice and not from a SEBI-registered adviser. You can lose money.
