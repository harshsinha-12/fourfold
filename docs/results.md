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
