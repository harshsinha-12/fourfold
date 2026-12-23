# Fourfold

Fourfold is an AI portfolio manager for Indian stocks, using paper money. The forward test starts with its first decision on 22 Dec 2026 and its first fills on 23 Dec 2026 (the 36 months count from 31 Dec 2026). The [frozen v2 rules](docs/rules-v2.md) govern the test.

## Paper trading

```mermaid
flowchart LR
    A[NSE daily archive] --> B[Fetch new session files]
    B --> C[Build paper Parquet data]
    M[Manual official index CSVs] --> C
    C --> D[Verify ledger by replay]
    D --> E[Fill pending paper orders]
    E --> F[Make due decisions]
    F --> G[Append decisions and fills]
    G --> H[Static dashboard and evidence]
    F --> I[Five isolated OpenAI runs]
    I --> F
```

### Run each month

1. Point Fourfold at the shared market data and pick an output location. `FOURFOLD_OUTPUT` defaults to `$FOURFOLD_DATA/fourfold`. The example keeps paper artifacts in the current worktree's ignored `data/` directory.
2. Add the official Total Returns Index CSVs manually under `manual/NIFTY 200/` and `manual/NIFTY200 MOMENTUM 30/`. Use the Reports > Historical Data > Total Returns Index export at niftyindices, up to one year per CSV. The dashboard lists missing coverage and uses a labelled price-plus-yield estimate when daily NSE prices support it. Nifty 200 price CSVs go under `manual_price/NIFTY 200/`. Daily NSE price closes extend the market filter after the last manually imported price.
3. Set `OPENAI_API_KEY` and `FOURFOLD_AI_USD_INR` (your rupees per dollar). Each AI run calls `gpt-6.2-sol` through the API with no tools, and its cost at list price is charged to that portfolio. Never put the key in a file inside this repository.
4. Run `monthly` after the month-end close and after the next session publishes its opening price, or run it every day. It uses cached NSE files, downloads missing new files through the existing rate-limited downloader, builds into a separate paper folder, verifies recorded decisions and fills, then processes new sessions in order. `monthly --offline` skips downloads and the separate rebuild and uses the latest available paper build, falling back to the base built data. If an audit stops, review the reported date and restore or investigate the input files. Keep the original ledger. If NSE has genuinely corrected a file, `monthly --accept-revision "reason"` appends the correction beside the original record. A missing or rejected API key stops the run before any AI decision is recorded.

```bash
export FOURFOLD_DATA="/Users/harshsinha/VS Code/fourfold/data"
export FOURFOLD_OUTPUT="$PWD/data/fourfold"

./.venv/bin/python -m fourfold monthly
./.venv/bin/python -m fourfold status
open "$FOURFOLD_OUTPUT/paper/index.html"

./.venv/bin/python -m fourfold demo --month 2023-11
open "$FOURFOLD_OUTPUT/demo/2023-11/index.html"
```

The dashboard is a self-contained HTML file. The `paper/ledger.sqlite` file keeps the verified sequence, orders, fills and full model prompts and replies. Daily values, rankings, holdings, monthly random-run values and attribution are exported to `paper/evidence.json` after the first decision. The random runs also have decision and fill digests in the ledger. Keep the ledger private and back it up. A changed input that changes a sealed decision or fill raises an audit error and leaves the previous dashboard marked with that error.

The historical demo uses one pre-2024 month, with the AI runs holding cash. The optional `ai-smoke` command makes a single model call with fictional numbers, stores the result at `demo/ai-smoke.json` and never writes to the paper ledger. `--ai-command` or `FOURFOLD_AI_COMMAND` can point to a stand-in executable for testing.

## Run it in the cloud

```mermaid
flowchart LR
    T([08:37 IST, then four times each evening]) --> A[GitHub Actions<br/>runs the engine]
    A <-->|data and ledger| R[(Cloudflare R2<br/>private bucket)]
    A <-->|five calls a month| O[OpenAI]
    A -->|copy| S[(Supabase)]
    R -->|site.json, read only| V[Vercel<br/>web/]
    V --> U([you])
```

1. **Bucket.** In Cloudflare R2, create a private bucket and an API token with *Object Read & Write*, limited to that bucket.
2. **Seed it once** from the machine that has `data/` (needs `brew install rclone`):
   ```bash
   export R2_ACCOUNT_ID=... R2_ACCESS_KEY_ID=... R2_SECRET_ACCESS_KEY=... R2_BUCKET=...
   scripts/cloud.sh seed
   ```
3. **Secrets.** In GitHub, Settings > Secrets and variables > Actions, add the four `R2_` values, `OPENAI_API_KEY` and `FOURFOLD_AI_USD_INR`.
4. **Test.** Actions > daily paper run > Run workflow. Until the secrets exist, runs do nothing.
5. **Website.** Import the repository in Vercel with Root Directory `web` (a Next.js app; `npm install && npm run dev` in `web/` runs it locally), and set the four `R2_` variables there (a second, read-only token is better). The standings page is public.
6. **One ledger only.** If the Mac job is installed, remove it: `scripts/install-autorun.sh remove`.

**Supabase copy (optional).** Create a project, run [supabase/schema.sql](supabase/schema.sql) once in its SQL editor, and add the `SUPABASE_URL` and `SUPABASE_SECRET_KEY` (`sb_secret_...`) secrets. After each run the daily values, standings, holdings, trades, AI reasons and every ledger record are copied there, privately. The ledger in R2 stays the record: if the two differ, empty the tables and run the workflow again.

**Index CSVs without a local copy.** In the R2 dashboard, upload each download straight into `manual/NIFTY 200/`, `manual/NIFTY200 MOMENTUM 30/` or `manual_price/NIFTY 200/`. The next run picks it up.

**Ledger fingerprint (off by default).** Set the repository variable `PUBLISH_LEDGER_FINGERPRINT` to `true` and each day's ledger chain hash is committed to `docs/ledger-fingerprints.txt`, so a later edit of past records would show.

**Missed runs.** Create a free check at [healthchecks.io](https://healthchecks.io) with a period of 12 hours and a grace of 6, and save its ping URL as the `HEALTHCHECK_URL` secret. It emails you when a run fails or never happens. The standings page also warns when the last completed run is more than 36 hours old.

GitHub emails you when a scheduled run fails. Scheduled runs can start late, which is harmless here. Each run also stores a dated copy of the ledger under `backups/` in the bucket. Index Total Returns CSVs are still downloaded by hand (see below).

### Or on your own Mac

```bash
scripts/install-autorun.sh          # daily at 08:30 and 21:00
scripts/autorun.sh                  # the same run, by hand
scripts/install-autorun.sh remove
```

Put `OPENAI_API_KEY=...` and `FOURFOLD_AI_USD_INR=...` (and optionally `HEALTHCHECK_URL=...`) in `~/.config/fourfold/env` with mode 600. A run missed while the Mac slept happens on wake. Failures raise a notification and are logged to `~/Library/Logs/fourfold.log`, and the ledger is copied to `~/fourfold-backups/`.

## Data flow

```mermaid
flowchart LR
    subgraph NSE["NSE archive files (static)"]
        B[bhavcopy<br/>old + 2024 UDiFF]
        P[PR bundle<br/>Bc actions, index closes, ffix weights]
        I[ind_close_all<br/>index close + yield]
        R[symbolchange, delisted,<br/>equity list, Nifty 200 today]
    end
    M[Manual TRI CSVs<br/>niftyindices]

    NSE -->|download: cached, resumable, rate limited| RAW[(data/raw<br/>never modified)]
    RAW --> ID[identity<br/>one security_id per company]
    ID --> PX[(prices<br/>raw)]
    RAW --> AC[actions<br/>parse purpose, factors]
    PX --> AD[adjust]
    AC --> AD
    AD --> ADJ[(adjusted<br/>price + total return)]
    PX --> MB[(membership<br/>monthly, source flagged)]
    RAW --> BM[(benchmarks)]
    M --> BM
    ADJ --> V{validate}
    MB --> V
    BM --> V
```

## Run it

```bash
python3 -m venv .venv && ./.venv/bin/pip install -e '.[dev]'
./.venv/bin/python -m fourfold download   # hours; safe to stop and rerun
./.venv/bin/python -m fourfold build      # offline, a few minutes
./.venv/bin/python -m fourfold validate   # writes data/built/validation.json
./.venv/bin/pytest
```

`data/fourfold.duckdb` exposes each Parquet file as a view:

```sql
SELECT p.date, p.symbol, p.close AS raw_close, a.adj_close, a.tr_close
FROM prices p JOIN adjusted a USING (security_id, date)
WHERE security_id = 'RELIANCE' ORDER BY date DESC LIMIT 5;
```

## Tables

| Table | What is in it |
| --- | --- |
| `prices` | Raw daily OHLC, previous close, volume, traded value. Series EQ, BE, BZ. ETFs removed |
| `adjusted` | `adj_*` (splits, bonuses, rights, demergers) and `tr_close` (also reinvests dividends) |
| `corporate_actions` | One row per event with `price_factor`, `div_factor` and `method` |
| `unparsed_actions` | Announcements that could not be applied, with the reason |
| `securities` | First and last date, symbols, ISINs, trading / delisted / stopped |
| `membership` | Monthly universe with `effective_from` and `source` |
| `benchmarks` | Index closes and total return (`source` says official or proxy) |
| `index_weights` | NSE's daily constituents and free-float weights, 2010 to mid 2013 |

`adjusted` is back-adjusted from the latest date, so use it for returns and indicators. For anything that depends on
the price as it traded (share price cap, whole-share fills, circuit locks) use `prices`.

## Coverage (build of 19 Dec 2026)

| | |
| --- | --- |
| Prices | 7.3 million rows, 4,452 sessions, 1 Jan 2009 to 18 Dec 2026 |
| Securities | 3,431: 2,668 trading, 527 stopped, 236 delisted. 410 funds removed |
| Corporate actions | 22,934 (21,114 dividends, 604 bonuses, 593 splits, 338 rights, 239 demergers or schemes, 46 inferred) |
| Membership | monthly from mid 2009; 100 names a month are official from 2010 to Apr 2013, the rest is proxy |
| Download | 1.9 GB, no failed requests |

## Known gaps

| Gap | Size |
| --- | --- |
| Membership proxy differs from the official Nifty 200 | 41 of today's 200 are missing from it (159 match) |
| Proxy against official CNX 100, 2010 to 2013 | 93% of members captured on average, 90% at worst |
| Official total return | needs manual CSVs. With them: Nifty 200 2009 to 2026, Momentum 30 2020 to 2026, both equal to the factsheet over 5 years |
| Momentum 30 proxy is poor | 2020 to 2023: 29.13% a year against an official 25.47. Use `official_manual` rows wherever they exist |
| Actions not applied | 339: 328 symbols with no prices (mostly ETFs), 8 with no matching price gap, 3 with no ratio |
| Approximate factors | 239 demergers and schemes from market prices, 33 rights without face value, 20 rights without price (not adjusted) |
| 2009 | no announcements; only splits and bonuses inferred from price gaps, so no dividends or rights |
| ISIN | missing on 810,583 rows (older files), so identity there relies on symbols |
| Not sourced yet | sector classification, 91 day T-bill or liquid fund yield |

## Terms of use: read before running the downloader

Checked 19 Dec 2026.

- [NSE terms](https://www.nseindia.in/static/nse-terms-of-use): "User is prohibited to conduct any systematic or
  automated data collection activities (including scraping, data mining, data extraction and data harvesting) on or in
  relation to our Website / Mobile Application." Copying or storing content also needs prior written permission.
- [NSE Indices terms](https://www.niftyindices.com/terms-of-use): "You may not conduct any systematic or automated data
  collection activities ... without our express written consent." Personal, non-commercial use only, and index data
  use needs a licence.

The downloader takes only published static files from `nsearchives.nseindia.com`, never `/api/` and never
niftyindices, sends an honest User-Agent, keeps under about 2.5 requests a second and stops on a 403. That lowers the
load on NSE. It does **not** make automation permitted. Keep the data private, do not redistribute it, and get written
permission or a licensed vendor before real money or any commercial use.

## How the harder parts work

**Identity.** `symbolchange.csv` is followed forward in time, a symbol reused by another company is split off, and
remaining renames are merged by ISIN when their date ranges do not overlap.

**Adjustment.** NSE's `PREVCLOSE` is not adjusted on ex-dates, so factors come from the `Bc` announcements in the
daily PR bundle. Splits and bonuses use the announced ratio, rights use the theoretical ex-rights price, dividends go
into `tr_close` only. Demergers have no published ratio, so the factor is the ex-date opening gap
(`method = market_implied`, or the close when the open missed a fall of over 40%). A truncated or ratio-less
notice takes its ratio from the price gap (`ratio_from_price`). A large split or bonus is applied only if the price gap confirms it, since NSE sometimes moves or cancels an
ex-date. Where there is no announcement (all of 2009), a split or bonus is inferred from the price
gap and flagged `inferred_*`.

**Membership.** The archive has no historical Nifty 200 list. Each month end, the list is the official CNX 100 members
where known (2010 to mid 2013), filled to 200 with the highest median traded value over the prior 126 sessions. It
applies from the next session and uses no later data.

Agreed on 20 Dec 2026: backtests run on this list and call it the **200 most traded** universe, not the Nifty 200.
The Nifty 200 total return index is still the benchmark.

**Benchmarks.** Official total return history sits behind niftyindices, which forbids automation. Download the CSVs by
hand (Reports > Historical Data > Total Returns Index, one year per file) into `data/manual/NIFTY 200/` and
`data/manual/NIFTY200 MOMENTUM 30/`, any file names, and rebuild. Until then `benchmarks`
holds a proxy, price index plus published dividend yield, labelled `proxy_price_plus_yield`.

## Backtester

Rules are frozen in [docs/rules.md](docs/rules.md), committed before the first run. **The fixed rules failed the locked test**: see [docs/results.md](docs/results.md).

```mermaid
flowchart LR
    D[(data/built<br/>+ official TRI)] --> R[rank<br/>past data only]
    R --> E[engine<br/>fills, charges, tax]
    E --> C{six pass marks}
    B[build 2010-19<br/>sanity only] --> V[validate 2020-23] -->|only if it passes| L[locked 2024-26<br/>once]
```

```bash
./.venv/bin/python -m fourfold backtest build      # also: validate, locked
```

It needs the hand downloaded files: total return CSVs in `data/manual/` and Nifty 200 price CSVs in
`data/manual_price/NIFTY 200/`. Results, every trade, decision, monthly ranking and random run go to
`data/results/<period>/`. These historical runs use the frozen v1 engine. The recorded locked run is shown under **V1 history** in the paper dashboard.

## Validation gate

The original gate, "rebuilt Nifty 200 roughly matches the official one", cannot be met: Nifty 200 is free-float
weighted and the archive has neither its historical members nor free-float factors for recent years. `validate` runs
this substitute, **which still needs approval**:

1. Rebuild Nifty 50, Nifty 100 and Nifty 500 from NSE's own daily weights (2010 to mid 2013) and compare with the
   official closes, with unadjusted returns as the control.
2. Check the adjusted return across every split and bonus.
3. List every unexplained one-day move over 25% while a stock is in the universe.
4. Measure the membership proxy against the official lists that do exist.

Results, adjusted prices against unadjusted:

| Index, 2010 to May 2013 | Tracking error, % a year | Unadjusted |
| --- | --- | --- |
| Nifty 50 | 0.05 | 4.00 |
| Nifty 100 | 0.03 | 3.37 |
| Nifty 500 | 0.04 | 2.21 |

All 1,197 applied splits and bonuses leave an adjusted move under 25%. 111 one-day moves over 25% remain while a stock
is in the universe (55 falls). The largest falls are not known to be data errors, but they have not all been checked
against news. From mid 2013 there are no index weights, so later adjustments rest on checks 2 and 3 only.
