# Trading Desk: daily buy/sell signals for NSE stocks

A rule-based swing-trading bot for Indian stocks. Every weekday evening it scans ~190 large NSE
stocks, decides what to buy and sell at the next open **for the budget you give it**, and updates a dashboard.
It gives signals only. It never places orders; you place them in your broker app.

## Your daily routine

1. Evening: open the dashboard (or read the Telegram message).
2. Next morning at 9:15: place the BUY / SELL orders shown on the order slips, as delivery (CNC) market orders.
3. For every stock you hold, keep a GTT sell order at the stop-loss shown. When the stop moves up, update the GTT.

Most days the answer is "no orders, hold".

## The rules

| | |
|---|---|
| Market filter | New buys only while Nifty 50 is above its 200-day average |
| Buy | Stocks in an uptrend (close > 50-day avg > 200-day avg, 200-day rising), strongest 6-month gain first, whenever a slot is free |
| Size | Risk 1.5% of the account per trade (distance to stop), capped at 1/6 of the account per stock, whole shares only |
| Sell | Trailing stop-loss at highest close minus 3 x ATR, or a close below the 50-day average |
| Timing | Decided on the close, acted on at the next open. A buy is skipped if the stock opens more than 3% higher |

## Backtest (Oct 2017 to Dec 2026, Rs 50,000, after costs)

| | Strategy | Nifty 50 |
|---|---|---|
| Yearly return | 15.2% | 10.6% |
| Worst fall | -25.5% | -38.4% |

532 trades, 38% winners, average win about 2.6x the average loss.

Read this before trusting those numbers:

- **Survivorship bias.** The test uses today's large stocks, which by definition did well. Real results will be lower.
- **Settings were checked, not optimised.** All 36 combinations tried (risk 1-2%, 5-10 positions, stop 2.5-4 ATR) made
  7-24% a year and were profitable in both halves of the period. The defaults are a middle setting, not the best one.
- **Small budgets do badly.** At Rs 10,000 the same rules made about 2% a year: the Rs 16 demat charge per sale and
  whole-share sizing eat the edge. Rs 25,000 is a sensible minimum.
- Nifty figures exclude dividends (roughly 1.3% a year more).
- It loses on most trades and will sit through falls of a quarter of the account. Paper-trade it for a month first.

## How it runs

It is one small web app on Vercel:

- `public/index.html` is the dashboard.
- `app.py` is the server: it checks the password, saves the budget, and runs the bot.
- Vercel Cron calls `/api/cron` at 18:00 IST on weekdays (protected by `CRON_SECRET`), which is the daily run.
- The portfolio is kept in a private Vercel Blob store. Nothing personal is in this repository.

**Budget:** set it in the dashboard under Settings and change it whenever you like. Raising it is treated as a
deposit and gets invested as slots free up (existing holdings are not topped up). Lowering it is a withdrawal;
if that is more than the free cash, the dashboard tells you how much to sell.

**Password:** add an environment variable `DASHBOARD_PASSWORD` to the Vercel project and redeploy. Until it is
set, anyone with the link can open the dashboard and change the budget. Five wrong attempts lock the login for
15 minutes. Changing the variable signs everyone out.

**Telegram (optional):** add `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` to get the daily message on your phone.

Run it on your own machine: `pip install -r requirements.txt pytest && flask run` serves the API (the portfolio
then lives in `.data/`). Tests: `pytest`.

## The model portfolio

The bot keeps a model account that assumes you took every signal at the open, and bases its sell signals on it.
If you skip a trade or get a different quantity, the model and your real account drift apart until the next
Upstox sync corrects it.

## Upstox

Orders stay manual in the Upstox app: Upstox's official MCP server is **read-only** (holdings, positions,
orders, funds), works only inside Claude, and needs a browser login once a day.

What it adds: ask Claude to "sync Upstox" and it reads your real funds and holdings and posts them to the app.
The bot then corrects its own positions to match what you really hold (for stocks on its list), and the
dashboard shows your Upstox account and warns when your available funds are less than the cash the bot is
planning with. Sync again after you trade. Steps for Claude are in `CLAUDE.md`.

## Files

- `bot.py`: price download, rules, backtest (one engine drives both the backtest and the live portfolio)
- `app.py`: web server (dashboard API, password gate, budget, daily run)
- `public/index.html`: the dashboard
- `config.json`: risk settings (the budget is set in the dashboard, not here)
- `universe.txt`: stocks scanned (NSE symbols)
- `vercel.json`: daily schedule and function settings
- `test_bot.py`, `test_app.py`: checks for sizing, fills, stops, costs, look-ahead, budget changes and the password gate

## Limits

- Prices come from Yahoo Finance's public chart endpoint (free, unofficial, can break or be wrong on a given day).
- Demergers and symbol changes can look like price crashes and trigger a false stop. Check the news before acting on a strange signal.
- Not investment advice and not from a SEBI-registered adviser. You can lose money.
