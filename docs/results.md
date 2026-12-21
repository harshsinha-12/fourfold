# Fourfold: fixed rules results

Run on 21 Dec 2026 with the [frozen rules](rules.md), code `3627136`. No rule was changed and no version was chosen after seeing a result.

**Verdict: FAIL.** The fixed rules passed validation and failed the locked test.

Yearly return after all charges and tax, with 0% on idle cash (7% in brackets).

| | Build 2010-19 | Validate 2020-23 | Locked 2024 - Nov 2026 |
| --- | --- | --- | --- |
| Fixed rules | 10.9% (13.5) | 30.3% (30.0) | **2.7% (5.7)** |
| Nifty 200 fund | 9.8% | 17.5% | 8.8% |
| Momentum 30 fund | not available | 23.7% | 4.8% |
| Worst fall, rules | 31.5% | 25.4% | 36.8% |
| Worst fall, Nifty 200 | 30.7% | 38.1% | 17.9% |
| Verdict | no pass mark | pass | **fail** |

## Pass marks on the locked test

| Mark | 0% cash | 7% cash |
| --- | --- | --- |
| Beats Nifty 200 by 2 points | fail | fail |
| Worst fall no deeper than the index | fail | fail |
| Beats the index with costs doubled | fail | fail |
| Beats the index in 9 of 11 small changes | fail (0 of 11) | fail (0 of 11) |
| Beats 95% of both random tests | fail (beat 8% and 52%) | fail (beat 13% and 62%) |
| Beats Momentum 30 | fail | pass |

## What to keep in mind

- In validation the top 8 stocks made 77% of the profit.
- On the locked test the rules did worse than most random picks from their own top 30.
- Three years is short. This fails the rules; it does not prove momentum never works.
- The universe is the 200 most traded stocks, sector labels are today's, and T-bill history is missing.
- The AI manager was not built or tested.
- The 2024-2026 period is now used. Any new rule can only be judged fairly on data after Nov 2026.

## Why it lost (diagnosis, 21 Dec 2026)

Worked out after the result, from the records the locked run saved. No rule was changed and nothing was retested.
These are explanations of one episode, not evidence for a new rule.

**The two falls are different shapes.** The rules fell 36.8% from 15 Jul 2024 to 23 Mar 2026 and had not recovered by
Nov 2026. The index fell 17.9% from 26 Sep 2024 to 28 Feb 2025 and had recovered by Jan 2026. Over the rules' own
window the index was down 9.8% and Momentum 30 down 25.3% (price indices).

| From | To | Rules | Nifty 200 fund | Average cash |
| --- | --- | --- | --- | --- |
| 15 Jul 2024 | 31 Dec 2024 | -13.4% | -3.8% | 9% |
| 31 Dec 2024 | 30 Jun 2025 | -10.6% | +6.8% | 79% |
| 30 Jun 2025 | 31 Dec 2025 | -6.8% | +2.3% | 30% |
| 31 Dec 2025 | 23 Mar 2026 | -12.4% | -13.3% | 18% |

1. **A crowded bet at the peak.** 14 stocks and 4% cash: 29% in financial services, 28% in capital goods, and about 55%
   in government owned companies (that last label is our own reading, not a data field). The 10% stock and 30% sector
   caps did not limit this kind of overlap. From peak to trough the top 15 ranked stocks of that month fell 32.5% on
   average, the other ranked stocks 12.1%.
2. **The style fell too.** Momentum 30, a published momentum index, fell 31.7% in the same stretch of the market.
3. **Selling did not stop it.** Most peak holdings were sold within one to four months, and many fell further after.
   Stocks held at the peak account for 13.0 points of the fall. Stocks bought afterwards account for 23.9.
4. **The replacements failed.** Of 51 positions opened and closed during the fall, 20% made money, the average was
   -3.1%, and they were held about three months.
5. **It missed the first rebound.** It was 79% in cash in the first half of 2025 while the index rose.
6. **The ranking had no skill here.** Over 34 months the top 15 returned 0.65% in the following month against 0.77% for
   all ranked stocks, and beat them in 14 months. (Price returns. 2026 alone was positive.)

**What did not cause it.** Data errors (none found). Monthly trading against leaving holdings alone added a little
(sum of monthly differences +4.7 points; helped 12 months, hurt 19). Charges and tax, net of dividends, were about
Rs 10,700 of the Rs 36,000 gap to the index fund at the end: they widened the gap but did not make the fall.

The safety brake triggered on 8 Nov 2024 and 18 Jul 2025. It only pauses buying; it does not sell.
