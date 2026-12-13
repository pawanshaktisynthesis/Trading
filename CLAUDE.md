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

## Checks

`pip install -r requirements.txt pytest && pytest`. `GET /api/health` on the live site shows whether
storage, prices, the password and the schedule are wired up.
