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

## Setup

The repo is public, so nothing personal is stored in the clear. Your budget and password live in GitHub
secrets; the dashboard and the portfolio file are encrypted with the password (AES-256-GCM).

1. **Secrets:** repo Settings > Secrets and variables > Actions > New repository secret. Add both:
   - `BUDGET`: your amount in rupees, digits only (for example `40000`).
   - `DASHBOARD_PASSWORD`: a long passphrase, four or more random words. The encrypted page is public,
     so a short password can be guessed offline.
2. **First run:** Actions > Daily signals > Run workflow. After that it runs by itself at 18:00 IST on weekdays.
   Without both secrets the run stops and publishes nothing.
3. **Dashboard:** Settings > Pages > Deploy from a branch > this branch, folder `/docs`. Do this after step 2.
   The page asks for the password and decrypts in your browser; let the browser save it.
4. **Telegram (optional):** create a bot with @BotFather, then add secrets `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`.

**Changing the budget:** update the `BUDGET` secret. An increase is treated as a deposit and gets invested as
slots free up (existing holdings are not topped up). A decrease is a withdrawal; if it is more than the free
cash, the dashboard tells you how much to sell.

**Changing the password:** add the current one as `OLD_DASHBOARD_PASSWORD`, set the new `DASHBOARD_PASSWORD`,
run the workflow once, then delete the old secret.

Run it yourself: `pip install -r requirements.txt && BUDGET=40000 python bot.py` (add `DASHBOARD_PASSWORD=...`
to read or write the encrypted portfolio). Tests: `pytest`.

## The model portfolio

`state/portfolio.enc` is a model account that assumes you took every signal at the open. Sell signals are
based on it. If you skip a trade or get a different quantity, correct it on your own machine:

```
export DASHBOARD_PASSWORD='...'
python -c "import bot, json; print(json.dumps(bot.load_state(), indent=1))" > p.json   # decrypt
# edit p.json, then:
python -c "import bot, json; bot.save_state(json.load(open('p.json')))" && rm p.json    # encrypt, then commit
```

## Upstox

The bot does not talk to Upstox. Upstox's official MCP server is **read-only** (holdings, positions, orders,
funds, profile), needs a browser login once a day, and cannot place orders. Orders stay manual in the Upstox app.

Where it helps: connected to Claude, it lets Claude read your real funds and holdings and tell you where the model
portfolio differs from your account. To connect, in Claude open Settings > Plugins >
Add marketplace > `upstox/upstox-plugin-marketplace`, install `upstox-mcp`, then connect the `upstox` connector.

## Files

- `bot.py`: data download, rules, backtest, daily run (one engine drives both the backtest and the live portfolio)
- `config.json`: risk settings (the budget is not stored here)
- `universe.txt`: stocks scanned (NSE symbols)
- `dashboard.html`: dashboard template; the built page is `docs/index.html`
- `test_bot.py`: checks sizing, fills, stops, costs and that indicators never look ahead

## Limits

- Prices come from Yahoo Finance's public chart endpoint (free, unofficial, can break or be wrong on a given day).
- Demergers and symbol changes can look like price crashes and trigger a false stop. Check the news before acting on a strange signal.
- Not investment advice and not from a SEBI-registered adviser. You can lose money.
