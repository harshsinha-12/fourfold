# Fourfold v2: paper trading rules

**Status: FROZEN on 21 Dec 2026, before any version 2 code.** Paper money only. The owner delegated the choice of numbers.

One check was made before freezing, with no returns calculated: from 2010 to 2023, 2.4% of top 15 pairs moved together at
0.40, and a group of four or more appeared in 19% of months. So the cap acts sometimes, not constantly.

## Why, and what this cannot claim

The first version failed its locked test. One cause was crowding: holdings that moved together. This version adds a cap for
that. It was designed after seeing 2024-2026, so **no result on data up to Nov 2026 counts**. The cap may reduce falls.
It does not fix the ranking, which showed no skill in 2024-2026.

## The one new rule: the together cap

- **Moving together:** two stocks whose daily returns, after subtracting Nifty 200's return that day, have a correlation
  of **0.40 or more** over the last 126 sessions (about 6 months).
- **A stock's group:** itself plus every holding that moves together with it.
- **On buying:** the group may be at most **25%** of the portfolio. The buy is shrunk to fit, and skipped if under 3%.
  Buys are checked in rank order.
- **After buying:** at each monthly decision, if a group is above **35%**, sell all its members in proportion until it is
  25%. Largest group first.

0.40, 25% and 35% are judgement calls. No return has been tested with them.

Details: both series are daily total returns for the stock and the Nifty 200 price return for the index. A stock with under
127 sessions of history moves with nothing. Groups are pairwise (partners of the stock), not chains. Trims are whole
shares, rounded down, after ordinary sells and stock trims and before buys.

## Unchanged from version 1

| Topic | Rule |
| --- | --- |
| Universe | 200 most traded, 13 months history, Rs 10 crore a day, share price under Rs 20,000 |
| Ranking | 12-1 and 6-1 month momentum divided by 1 year volatility |
| Timing | Decide at month end, fill next session's open, 0.1% slippage |
| Buy and sell | Buy rank 15 or better above the 200 day average. Sell below rank 30 or under the average |
| Market filter | No new buys while Nifty 200 is below its 200 day average |
| Limits | Rs 2.5 lakh (amended, see below), 15 stocks, 10% each (trim above 12.5% to 10%), 30% per sector, 5 new buys a month |
| Brake | 15% below peak: no new buys for 4 weeks |
| Money | Same charges and capital gains tax, 30% slab on dividends, idle cash 0% |

All other definitions are as in docs/rules.md, section 12.

## Amendment 1: starting capital (21 Dec 2026)

The owner changed starting capital from Rs 2 lakh to **Rs 2.5 lakh per competitor**: version 2, the version 1 control,
each AI run, both index funds, both random tests and the small-change variations. It was made before the first decision,
with an empty ledger, so the 36 month clock is unchanged. All percentage limits and pass marks stay as written. The
Rs 20,000 share price cap and the tax exemption stay in rupees. Version 1's backtest results were run with Rs 2 lakh.

## Amendment 2: AI calls through the API (21 Dec 2026)

Made before the first decision. With `ANTHROPIC_API_KEY` set, each AI run calls the Anthropic API instead of the local
CLI: the same pinned model, instructions and numbers, no tools, effort `medium`, and a JSON schema for the reply shape.
There is no fallback model, so a refusal or a cut-off reply is recorded and means hold. Model cost is charged at list price.

## Amendment 3: the AI manager is an OpenAI model (22 Dec 2026)

The owner chose OpenAI, before the first decision. The model is **`gpt-6.2-sol`** through the Responses API, effort
`medium`, no tools, with the same instructions, numbers, limits and pass marks. This replaces the model and the call path
named above and in Amendment 2. Cost is charged at list price ($2 input, $10 output per million tokens).

## Amendment 4: start on 22 Dec 2026 (22 Dec 2026)

The owner moved the start before any decision, fill or price after 22 Dec was recorded. The first decision uses the
22 Dec 2026 close and fills at the 23 Dec open. It ranks the stock list fixed at the 30 Nov month end. The 31 Dec
month-end decision happens as usual. The 36 holding months are still counted from 31 Dec 2026 and end in December
2029; the days before are a stub that counts toward returns, falls and tax, but not toward the month count. The cap of
5 new buys a month applies again on 31 Dec. All percentage limits and pass marks stay as written. This replaces the
dates named elsewhere in this document.

## Pass marks

Data: only after 30 Nov 2026. First decision 31 Dec 2026, first fill 1 Jan 2027. Version 2 must be frozen before that.

**Verdict after 36 monthly decisions (end of 2029).** All must hold:

1. Beats the Nifty 200 total return fund by 2 points a year after costs and tax.
2. Worst fall no deeper than the fund's.
3. Still beats the fund with charges and slippage doubled.
4. Beats the fund in at least 12 of 15 small changes (version 1's 11, plus together level 0.30 and 0.50, group cap 20% and 30%).
5. Beats 95% of both random tests, which follow the same limits.
6. Beats the Momentum 30 fund.

**Checks along the way**

- **Every month:** report version 2, version 1 (as the control), both funds, the largest group and every trade.
- **At 3 and 12 months:** check only that each decision and fill matches the written rules. No performance verdict and no
  rule changes.
- **Early fail:** if at any month end version 2's worst fall is more than 10 points deeper than the fund's, it fails.
- **Real money:** only after a pass at 36 months, with your approval of every order.

Any rule change starts a new version with a new 36 month clock.

## Needed each month

New NSE price files, and the Nifty 200 price and total return files downloaded by hand.

## AI manager (paper only)

- One call per run per month, using Claude `claude-opus-5-5` through the local CLI with no tools. **5 independent runs**, each
  with its own paper portfolio.
- It sees only numbers for the top 30 and its own holdings, under labels such as "Stock A". No names, dates or news.
- It returns buy, sell or hold with a target weight and a short reason. Code enforces every limit above, including the
  together cap. It may only buy from the top 30. An invalid or missing answer means hold.
- Every prompt and reply is saved.
- **Pass after 36 months:** marks 1, 2, 3 and 5 above, and the median of the 5 runs beats version 2 rules by 1 point a
  year. Model cost is counted if any is billed per call.
- If the model is retired, the replacement is logged and the AI's 36 months start again.

## Implementation log

- The first decision opens the paper test. The 36-month test ends after 36 completed holding months in December 2029. The initial decision is excluded from that holding-month count. An official Nifty 200 early drawdown failure persists in the scoreboard. Proxy comparisons are provisional and are recomputed when official files arrive.
- The Nifty 200 price series extends from the manual CSVs with the published daily NSE price closes. The two paper funds invest from the first fill session's official closing total return level, since these files supply closing levels only. If official data is stale, a clearly labelled price-plus-yield series bridges the gap. Missing levels are shown as gaps. A final performance verdict needs official coverage.
- A decision uses the last confirmed session of each period. A calendar rollover can confirm a close before the next bhavcopy arrives. A newly discovered session that changes a sealed decision or its fills stops processing for review. On a catch-up, the paper fill is still priced at the prescribed next-session open. The ledger records when the paper decision was processed.
- The two random tests copy v2's counts of ordinary full exits and submitted buys. Mandatory trims and tax sales are applied under each run's own limits. Both v2 and the AI median use those same two random distributions. An AI trade target can reduce an existing holding or open a new one. A model hold or invalid reply leaves mandatory trims, tax and corporate actions in effect. The doubled-cost AI simulation reuses valid actions from the matching run and applies them to its own state.
- The buy cap checks the candidate's direct group. The trim checks all holdings' direct groups, largest first, using the remaining positions after ordinary sells and single-stock trims. The 20% and 30% variations change the buy and trim target, with the 35% trim trigger held fixed. The weekly variation applies these checks at each weekly decision.
- The forward engine applies percentage purchase limits to executable open prices, resets the drawdown brake after 28 days, keeps the acquisition basis after cash for fractional shares, and measures long-term gains from the calendar anniversary. These corrections apply to the forward control too. The historical v1 engine and result files retain their original calculations. The 10-session exit at a 20% haircut still applies. The archive has no verified merger consideration feed.
- The Claude model stays pinned. If the model is retired, this build records the failed attempts and holds. Operator-controlled replacement, logging the new model, and restarting the AI's evaluation clock are still to be implemented when a replacement is selected.
- Verification on 21 Dec 2026, before the first decision. Records identify a stock by the first symbol it traded under, so a rename does not rewrite them. Sector is matched on the ISIN's issuer prefix, so a split's new ISIN does not change a past decision. A decision on a day that may still prove to be a month's last session waits until that is known. Corrected data that changes a sealed record stops the run until the owner accepts it with a written reason, and the original record is kept.
