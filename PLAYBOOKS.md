# Playbooks: what the desk knows, and how far to trust each

Three labels, used throughout:

- **TESTED HERE**: run on this repo's point-in-time Nifty 500 data with full Upstox charges. Numbers are quoted.
- **PUBLISHED**: has evidence in the literature or a long public record, but was not tested on this data.
- **LORE**: widely taught, no test here, weak or mixed public evidence.

The desk trades only what is TESTED HERE and passed. Everything else is for discussion, and can be tested on
request (see the last section). Saying "this is untested" is part of the answer, never a reason to guess.

## 1. What the desk trades: slow momentum (TESTED HERE, passed)

Rules are in `bot.py` and the README. In one line: Nifty 500 stocks above their 200-day average and in the
strongest tenth by 6- and 12-month return per unit of volatility; sold on a close below the 200-day average or
at the monthly review when out of the strongest quarter; no new buys while Nifty 50 is under its own 200-day
average; no price stop-loss.

- Record, Dec 2017 to Dec 2026: 13.8% to 16.8% a year by budget against 10.6% for Nifty 50, worst fall -49% to
  -62% against -38%. About 36 in 100 trades make money; a few large winners pay for everything.
- Where it hurts: it lost 33% in 2018 and 27% in 2025 while Nifty rose, and once waited 33 months for a new high.
  Momentum crashes when leadership rotates fast. Expect it; do not "fix" it mid-fall.
- Not in the figures: tax (gains inside a year are taxed at 20%, and the typical trade lasts about 5 months),
  delisted stocks (missing from the data), and the roughly 30 variants tried (some luck is baked in).
- Source of the idea: Jegadeesh and Titman (1993) on cross-sectional momentum; the ranking is the NSE
  Nifty200 Momentum 30 index method; the market filter is Faber's 10-month average rule on a daily clock.

## 2. Tested here and rejected

| Idea | What happened |
|---|---|
| Hand-picked stock list with a trailing stop-loss | Showed +15% a year on today's winners, lost 4% a year on the point-in-time test |
| Trailing or fixed price stop-loss on momentum | Cost more than half the return: stops sell the dip that winners recover from |
| Market-breadth gate (no buys when few stocks are above their 200-day average) | Worst fall improved only 2 to 4 points; stricter versions made the worst year worse |
| TimesFM 2.5 price forecasts (16,632 forecasts, 2019-2026) | Direction right 50.1% against 51.4% for "always up"; rank correlation +0.001; range no better than plain volatility |
| A Rs 5,000 budget, as 1 stock, 2 stocks or 5 slots of Rs 1,000 | -1.3%, +3.5% and +9.6% a year against 10.6% for Nifty; worst falls -80% to -58%; the 5-slot version paid Rs 8,459 in charges on a Rs 5,000 start |
| Intraday opening-range breakout | -0.26% a trade after charges, 148,405 trades |
| Intraday gap and go | -0.61% a trade |
| Intraday first-hour strength | -0.34% a trade |
| Intraday gap-down bounce | +0.42% a trade on paper, all of it from about 25 market-wide panic days; -0.07% on the other days |

Intraday also carries a 0.37% round-trip cost that every trade must beat. SEBI's own studies: 7 in 10 individual
intraday equity traders lost money in 2022-23, and 93 in 100 individual futures and options traders lost money
over 2021-24.

## 3. Trend and momentum playbooks (price only, so testable here)

- **Clenow, "Stocks on the Move"** (PUBLISHED): rank by the 90-day exponential regression slope times R-squared;
  skip stocks under their 100-day average or with a 15% gap; size by volatility (ATR) so each position risks the
  same; buy only while the index is above its 200-day average; rebalance on a fixed day. Close cousin of this desk.
- **Minervini, SEPA and the trend template** (LORE with a strong personal record): price above the 50, 150 and
  200-day averages, 150 above 200, the 200-day rising for a month or more, price at least 30% above the 52-week
  low and within 25% of the high, relative strength in the top 30%. Entry on a volatility contraction (VCP)
  breakout, stop 7 to 8% below. The template is testable here; the chart-pattern entry is judgement.
- **O'Neil, CAN SLIM** (LORE; AAII's screen has a good public record): current and annual earnings growth of 25%
  or more, something new, tight supply, a leader not a laggard, institutional buying, and a market in an uptrend.
  Cut every loss at 7 to 8%. Needs earnings data this desk does not have.
- **Darvas box** (LORE): buy a stock at new highs when it breaks the top of its recent range on volume; trail the
  stop under the range. The stop-loss finding in section 2 is a warning for it.
- **Weinstein stage analysis** (LORE): use the 30-week average; buy stage 2 (rising average, breakout from a base),
  never hold stage 4 (falling average). The desk's 200-day rule is the same instinct with fixed rules.
- **Turtles (Dennis and Eckhardt)** (PUBLISHED for futures): buy 20- or 55-day highs, exit on 10- or 20-day lows,
  risk 1% of equity per unit of ATR, stop at 2 ATR, add to winners. Built for diversified futures, not single stocks.
- **Livermore**: trade with the trend, add only to positions already in profit, never average down, sit tight.
- **Antonacci, dual momentum** (PUBLISHED): hold the stronger of two equity markets by 12-month return, and move to
  bonds when it trails cash. An asset-allocation rule; the Indian version would switch Nifty and debt funds.
- **Faber, 10-month average timing** (PUBLISHED): hold an asset only while above its 10-month average. Cuts the
  worst falls, gives up some return in choppy markets. This is the desk's Nifty filter.

## 4. Value and quality playbooks (need fundamentals: not testable here yet)

- **Graham**: buy well below conservative value; margin of safety first. **Buffett**: durable moat, high return on
  equity without much debt, sensible management, a fair price; hold for years.
- **Greenblatt, Magic Formula** (PUBLISHED): rank by earnings yield (EBIT over enterprise value) plus return on
  capital, hold 20 to 30 names, rebalance yearly.
- **Piotroski F-score** (PUBLISHED): nine accounting checks that separate improving cheap companies from value traps.
- **Lynch**: growth at a reasonable price, PEG under 1, know what you own. **Fisher**: scuttlebutt, hold great growers.
- **India**: Rakesh Jhunjhunwala (growth at a fair price, long holding, conviction sizing); Radhakishan Damani
  (value, consumer franchises, patience); Raamdeo Agrawal's QGLP (Quality, Growth, Longevity, Price); Vijay Kedia's
  SMILE (Small in size, Medium in experience, Large in aspiration, Extra-large market potential); Basant
  Maheshwari (concentrate in growth leaders, sell when growth slows).

The desk's stance: these may well work, but without point-in-time fundamentals it cannot test them, so it
explains them and does not issue orders from them. A famous investor's record is not evidence that a
simplified copy of the method works.

## 5. Money management (applies to every playbook)

- **Expectancy** = win rate x average win - loss rate x average loss. This desk wins 36 in 100 and is still
  profitable because winners are several times larger than losers. A high win rate proves nothing alone.
- **Fixed costs**: Upstox takes about Rs 70 per round trip, so a Rs 5,000 position starts 1.4% behind. Hence the
  Rs 10,000 slot and the rule that small budgets go to an index SIP first.
- **Drawdown math**: a 50% fall needs a 100% gain to recover. Size the stock money so that halving it is survivable.
- **Position sizing**: equal slots here. Kelly sizing overbets on estimated edges; if used at all, half-Kelly.
- **Diversification**: under three stocks the result is luck. Ten equal positions removes most single-stock risk.
- **Never average down** a momentum trade, and never widen an exit after entry.

**A monthly SIP into 5 stocks** (TESTED HERE, mixed): Rs 1,000 a month into each of 5 random Nifty 500 members,
20,000 baskets, 2.5% charges on every instalment, against a Nifty 50 index SIP. Over 9 years to Dec 2026 the
median basket made 1.9 to 2.0 times the money put in against 1.65 for the index and beat it 65 to 71% of the
time; over 5 years it was a coin flip (49 to 52%) and 16 to 19% of baskets ended below the money put in while
the index SIP made 23%. Four in ten single stocks lost money over 5 years. The 9-year edge is mid and small caps
outrunning the Nifty 50, which a broader index fund also captures; the spread between baskets is the cost of
having to pick. The lower figures assume half the companies now missing from the data lost 87%. Fractional
shares assumed, so real whole-share SIPs do a little worse. The desk has no tested way to choose the five.

**Picking the five for a stock SIP** (TESTED HERE, failed): four rules, each choosing 5 stocks from different
industries at 9 start dates (2018 to 2022) for a 5-year SIP. Pass mark, set first: beat both the index SIP and
the median random basket in 7 of 9. Strongest momentum managed both in 4 of 9, most traded in 1, lowest
volatility in 1, large and steady (the 5 calmest of the 100 most traded) in 0. Average result: random basket
1.70 times the money put in, momentum 1.61, index 1.41, most traded 1.40, large and steady 1.37, lowest
volatility 1.26. No rule picks better than chance; breadth, not selection, is what paid. Large and steady never
ended a window below the money put in (worst 1.05), so it is the low-regret list when the user insists on five.

## 6. What moves the Indian market (context for the daily brief)

| Factor | Usual effect | What to watch |
|---|---|---|
| RBI repo rate and liquidity | Cuts help banks, autos, real estate; hikes hurt them | Policy dates, CPI inflation against the 4% target |
| US Fed and the US 10-year yield | Higher US yields pull foreign money out of India | Fed meetings, `desk.py macro` |
| Foreign and domestic institutional flows | Sustained foreign selling caps rallies; domestic SIP flows cushion | Daily FII and DII figures |
| USD/INR | A weak rupee helps IT and pharma exporters, hurts importers | `desk.py macro` |
| Crude oil | India imports over 85% of its oil: expensive crude hurts the rupee, inflation, paints, airlines, oil marketers | Brent in `desk.py macro` |
| India VIX | Under about 15 is calm; a spike means wider daily swings | `desk.py macro` |
| Earnings season | Results move single stocks 5 to 15% overnight | Result dates for holdings and for stocks about to be bought |
| Budget, elections, monsoon, global shocks | Event risk the rules cannot see | The calendar |

The rules do not act on any of this directly: price and the 200-day filter are how news reaches them. The
brief reports these factors so the user understands the day and can skip a buy the evening before a known
event. It never turns a headline into an order.

Tax and plumbing: delivery trades settle T+1. Gains on shares held under a year are taxed at 20%; over a year
at 12.5% above Rs 1.25 lakh a year. Securities transaction tax is 0.1% on each delivery leg.

## 7. Testing a new playbook

Any price-only idea above can be tested the way `research.py` and `research_intraday.py` do it:

1. Write the rule and the pass mark down before running anything.
2. Use point-in-time membership (`membership.csv`), never today's index members applied to the past.
3. Charge full Upstox costs and fill at the next open.
4. Check both halves of the period, the result without the ten best stocks, and random halves of the universe.
5. Record the result in section 2 or section 1, whichever it earns, including when it fails.
