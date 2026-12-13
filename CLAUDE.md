# Trading Desk: notes for Claude sessions

The app is the Vercel project `trading-desk` (Flask, `app.py`), linked to this repo: a push to the
production branch deploys it. The portfolio is in a private Vercel Blob store, never in this repo.

## "Sync Upstox"

Upstox's official MCP is read-only and only works inside Claude, so the app cannot read the account
itself. When the user asks to sync, and only with data read in this same session (an old snapshot
would undo trades made since):

1. With the Upstox connector, read funds (`get-funds-margin`, segment `SEC`), `get-holdings` and `get-positions`.
2. Build the snapshot:
   - `cash`: `equity.available_margin`
   - one entry per stock: `symbol` (`trading_symbol`), `qty` = `quantity` + `t1_quantity`, plus today's net
     delivery quantity from positions (product `D`); `avg_price` (`average_price`); `last_price`
   - leave out anything with zero quantity; `as_of`: the time now in IST, as text
3. POST it as JSON to `/api/broker` on the project's production domain with
   `Authorization: Bearer <CRON_SECRET>`. Read `CRON_SECRET` from the project's production environment
   variables with the Vercel connector. Never print it or write it to a file in the repo.
4. Tell the user which positions changed (the response lists the bot's positions afterwards) and whether
   Upstox funds cover the cash the bot is planning with.

The account data is private: never put it in this repo, a commit message or any outside service.

## Chat and news

`/api/chat` sends `bot.briefing(report)` to Claude through Vercel AI Gateway (the request's `x-vercel-oidc-token`,
or `AI_GATEWAY_API_KEY`). `briefing` leaves out the Upstox snapshot; keep it that way. Headlines come from Google
News RSS in `bot.news` and are display-only: never feed them into the rules without a point-in-time test.

## Changing the rules

`RULES` in `bot.py` must be bumped whenever the trading rules change, so saved portfolios drop buys planned
under the old ones. Then run `python research.py` to rebuild `backtest.json` and update the README table.
Any rule change must be judged on the point-in-time test (`membership.csv`), never on today's members alone.

## Checks

`pip install -r requirements.txt pytest && pytest`. `GET /api/health` on the live site shows whether
storage, prices, the password, the schedule, the news feed and the chat's model token are wired up.
