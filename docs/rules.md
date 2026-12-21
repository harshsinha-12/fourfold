# Fourfold: frozen rules

**Status: FROZEN on 21 Dec 2026, committed before any backtest was run.** Later changes are logged at the bottom with a reason. A code bug may be fixed; a rule may not be changed because of a result.

Agreed by the owner: 2 point margin, Momentum 30 required, trim above 12.5% back to 10%, market filter on, 30% slab, and the 200 most traded universe.

## 1. Which stocks can be bought

All must be true on the decision date:

- In our **200 most traded** list on that date (agreed 20 Dec 2026). This is not the Nifty 200: it matches 159 of today's 200. **NEW:** measured by median daily traded value over 6 months, updated monthly, with official CNX 100 members kept for 2010 to April 2013.
- At least 13 months of price history.
- Median daily traded value of ₹10 crore or more (**NEW:** over the same 6 months).
- One share costs under ₹20,000.

## 2. Scoring

1. Momentum 12-1: return from 12 months ago to 1 month ago.
2. Momentum 6-1: return from 6 months ago to 1 month ago.
3. Divide each by the stock's 1-year volatility.
4. Standardise each across all qualifying stocks, then average the two.

Rank 1 is the strongest. **NEW:** returns include splits, bonuses and dividends.

## 3. When to buy and sell (the fixed-rules portfolio)

**NEW:** decide after the last close of each **month** (weekly is kept as a variation). This applies to all four portfolios. Sells happen first.

**Sell all of a stock if** its rank is below 30, or its price is under its 200-day average.

**Buy if** its rank is 15 or better and it is above its 200-day average. Highest rank first.

**No new buys if** the Nifty 200 is below its own 200-day average. Sells still happen.

**Size:** calmer stocks get more money (weight proportional to 1 / volatility).

**NEW:** size is set when a stock is bought and then left alone. Trim only if it grows past 12.5%, and then back to 10%. Rebalancing every week would pay tax and charges for little reason.

## 4. Limits, for every portfolio including the AI

- Starting capital ₹2,00,000. Whole shares only. No borrowing, no short selling.
- At most 15 stocks, 10% each at purchase, 30% per sector.
- **NEW:** the first portfolio can be bought in one go. After that, at most 5 new buys per monthly decision. (The handoff said 5 a week, which would take 3 months to fill the portfolio on a monthly schedule.)
- If value falls 15% from its peak (**NEW:** measured weekly), no new buys for 4 weeks, then the peak resets.

**Problem:** we have no historical sector data, and delisted companies have none at all. **NEW:** use today's sector labels and leave unlabelled stocks uncapped. This peeks slightly into the future.

## 5. The other portfolios

- **AI manager:** sees only numbers for the top 30 and its holdings, with names and dates hidden. Same limits. Invalid output means hold.
- **Random:** 1,000 runs picking from the top 30, with the same number of trades as the AI.
- **NEW, second random test:** 1,000 runs picking from all qualifying stocks. The first test cannot tell whether the ranking itself is worth anything.

### Two comparison strategies (NEW)

Same universe, limits, costs and schedule as the fixed rules. Only the ranking changes.

- **52-week high:** rank by today's price divided by the highest price of the past year. Closest to the high ranks first.
- **Low volatility:** rank by 1-year volatility, calmest first.

They are tests, not extra portfolios. Either can replace the main ranking only on build and validation results, never after seeing the locked test.

## 6. Order fills and costs

Orders fill at the next trading day's opening price, 0.1% worse than that (slippage).

| Charge | Rate |
|---|---|
| Brokerage | 0.1% per order, at least ₹5, at most ₹20 |
| Securities transaction tax | 0.1% on buys and sells |
| NSE transaction charge | 0.00307% each side |
| SEBI and investor protection fees | 0.0001% each, each side |
| Stamp duty | 0.015% on buys |
| Depository charge | about ₹20 per stock sold (nil under ₹100) |
| GST | 18% on brokerage, exchange, SEBI and depository charges |

From [Groww's pricing page](https://groww.in/pricing), read today. Please check brokerage on delivery trades in your own account.

**What this means at our size:** buying and later selling a ₹13,000 position costs roughly 0.85%, slippage included. If the portfolio replaces itself three times a year, that is about 2.5% a year before tax.

| Tax | Rate |
|---|---|
| Gain on shares held 12 months or less | 20% |
| Gain on shares held over 12 months | 12.5%, first ₹1.25 lakh a year exempt |

Tax rates come from secondary sources ([example](https://www.valueresearchonline.com/learn/stocks/ltcg-stcg-tax-stock-gains-fy-2026-27/)), not a government page. **NEW:** add 4% cess (from memory, unverified). Losses offset gains as the law allows. Dividends taxed at 30% plus 4% cess.

**NEW simplifications:** today's charges and tax rates apply to all past years. Everything is sold and taxed on the last day so comparisons are fair.

- Do not buy a stock locked at upper circuit, or sell one locked at lower circuit. Retry next day.
- **NEW:** if a holding stops trading for 10 sessions, exit at its last price minus 20%, and list every such case.
- **Changed at freeze:** idle cash earns **0%** in the test, because T-bill history is not sourced. This counts against the strategy. Each result is also shown at 7% a year. If the two give different verdicts, the verdict is **undecided** until real rates are in.

## 7. Benchmarks

1. **Nifty 200 total return** (includes dividends). The bar to beat.
2. **NEW:** **Nifty200 Momentum 30 total return.** You can simply buy a fund that tracks this. If we cannot beat it, we should buy the fund.

Both are charged an assumed 0.3% a year fund fee and taxed once at the end. Uses the official total return files downloaded from niftyindices.

## 8. Time periods

| Period | Use | Rule |
|---|---|---|
| 2010-2019 | Build | **NEW:** at most 20 variations, all logged |
| 2020-2023 | Validate | Choose one final version |
| Jan 2024 - Nov 2026 | Locked test | Run **once**. No tuning afterwards |

## 9. Pass or fail (all NEW, please argue with these)

**Fixed rules** must meet all of these, on validation and again on the locked test:

1. Beats Nifty 200 total return by at least 2 points a year after all costs and tax.
2. Worst peak-to-fall is no deeper than the index's.
3. Still beats the index with all charges and slippage doubled.
4. In at least 9 of 11 small changes, still beats the index. The 11 are: lookbacks 1 month shorter and longer, averages of 150 and 250 days, buy rank 12 and 18, sell rank 25 and 35, market filter off, trim off, weekly decisions.
5. Beats at least 95% of both random tests.
6. Beats Momentum 30 after costs and tax.

**AI manager** must pass 1, 2, 3 and 5, and also:

- Beat the fixed rules by at least 1 point a year, after model costs.
- Do so in the middle result of 5 repeated runs, not the best one.

**Paper trading** runs at least 3 months (**NEW:** one month now holds only one decision). It passes if every live decision and fill matches what the backtest logic would have done, with no unexplained gaps. It is **not** judged on profit.

**Real money** needs all of the above and your manual approval of each order.

**If something fails, it fails.** We do not retune and rerun the locked test.

## 10. What passing will not prove

- **The test is short.** If our returns differ from the index by about 10% a year (an assumption), three years cannot separate a 2 point edge from luck. Passing is a filter, not proof.
- **The AI may remember history.** Hiding names does not stop a model recognising March 2020. Only results after its training cutoff are clean evidence, so the AI's real test is mostly forward paper trading.
- **The locked period is not fully blind.** We already know Momentum 30 lagged the Nifty 200 over the last 5 years.

## 11. Dashboard (NEW, built after the backtester)

One page comparing the four side by side (value, return after costs and tax, worst fall) with Momentum 30 as a reference line, plus one page each for AI manager, fixed rules, random and Nifty 200.

**Overview:** side by side figures with the scorecard merged in, growth, fall below the last peak, and each portfolio's place in the random runs month by month.

**Portfolio pages:** which stocks and sectors made or lost the money, whether each month's trades beat leaving holdings alone, whether higher-ranked stocks did better the following month, monthly returns grid, rolling 1-year lead, one panel for stock and sector weights, costs and tax.

**Further down:** risk against return, and the spread of random runs. Later: risk share against money share.

Each chart states its method and how many months it rests on. Three years of monthly data is a small sample.

**The backtester must save from the start, for every portfolio:**

1. Daily value and cash, holdings, every trade with charges and tax, and each decision with its reason.
2. The full ranking of all qualifying stocks every month, including those not bought.
3. Every random run's monthly value.
4. What the portfolio would have been worth a month later had it made no trades (same holdings and tax cost), and the actual result beside it.
5. Profit, charges and tax attributed to each stock.

## 12. Exact definitions (fixed at freeze)

**Dates.** A month is 21 sessions, a year 252. Decisions use the last session of each month (week, for the weekly variation). Orders fill from the next session.

**Universe and ranking.** The ranking covers stocks in the latest monthly 200 list, with 273 sessions of history and ₹10 crore median daily value over 126 sessions. The ₹20,000 share price cap applies to buying only. A holding that drops out of the ranking is sold.

**Signals.** Momentum 12-1 is total return from 252 to 21 sessions ago, 6-1 from 126 to 21. Volatility is the standard deviation of daily total returns over 252 sessions, annualised. Scores are z-scores across ranked stocks, averaged. "Rank below 30" means a rank number above 30. The 200-day average uses split-adjusted closes over 200 sessions. The market filter uses the official Nifty 200 price index.

**Sizing.** A new buy gets (1/volatility) / sum of (1/volatility) over everything held after the sells plus everything being bought, capped at 10% of portfolio value and at available cash, rounded down to whole shares. Buys go highest rank first.

**Sectors.** The Industry column of today's Nifty 500 list. A buy is shrunk so its sector stays at or under 30%.

**First portfolio.** The 5-buy limit does not apply to the first decision that buys anything.

**Circuits.** NSE's archive has no circuit flag. A session with high equal to low and a move of 1.9% or more counts as locked. Unfilled buys are retried for 5 sessions, sells until filled.

**Corporate actions.** Splits, bonuses, rights, demergers and schemes change the share count by the price factor, with fractions paid in cash. Total cost and purchase date stay. Dividends are paid to cash on the ex-date, net of tax.

**Gains tax.** By financial year. Short term losses offset any gain, long term losses only long term gains, carried forward 8 years. Paid at the first decision of the next financial year; if cash is short, the largest holding is sold to cover it. No surcharge, no grandfathering.

**Brake.** Value is checked weekly. At 15% below the peak, no new buys for 28 days, then the peak resets to the current value.

**Charges.** Brokerage, STT, exchange, SEBI, protection fee, stamp duty, depository charge and GST as in section 6. "Doubled" doubles all of them and slippage, but not income tax.

**Scores.** Return is the yearly compound rate from ₹2,00,000 to the final value after selling everything and paying all tax. Worst fall uses daily values. Each period is a separate run starting in cash. The build period starts at the end of February 2010, the first date with 273 sessions of history.

**Random tests.** Each run copies the fixed rules' count of sales and buys at every decision, but chooses at random: from the top 30 in test one, from all ranked stocks in test two. Passing needs a return at or above the 95th percentile of both.

**Order of testing.** Build is a sanity check with no pass mark and no tuning. Then validation. **The locked test is run only if validation passes**, once. The two comparison strategies are reported on build and validation and do not replace the main ranking.

**Not covered by this test.** The AI manager is not built, so nothing here says anything about it.

## Change log

None.
