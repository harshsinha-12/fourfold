"""Run a test period and apply the pass marks in docs/rules.md section 9.

python -m fourfold backtest {build,validate,locked}
"""
import datetime as dt
import json
import multiprocessing as mp
import subprocess
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np
import pandas as pd

from . import config as c, costs, market as mk
from .engine import START_CASH, Portfolio

RESULTS = c.DATA / "results"
# name: (last session of this month starts the run in cash, last valuation date)
PERIODS = {
    "build": ((2010, 2), dt.date(2019, 12, 31)),
    "validate": ((2019, 12), dt.date(2023, 12, 31)),
    "locked": ((2023, 12), dt.date(2026, 11, 30)),
}
FUND_FEE = 0.003
CASH_RATES = (0.0, 0.07)
RANDOM_RUNS = 1000
MARGIN = 0.02

MAIN = mk.Params()
PERTURBATIONS = {
    "lookback 1 month shorter": replace(MAIN, long1=231, long2=105),
    "lookback 1 month longer": replace(MAIN, long1=273, long2=147),
    "150 day average": replace(MAIN, sma=150),
    "250 day average": replace(MAIN, sma=250),
    "buy rank 12": replace(MAIN, buy_rank=12),
    "buy rank 18": replace(MAIN, buy_rank=18),
    "sell rank 25": replace(MAIN, sell_rank=25),
    "sell rank 35": replace(MAIN, sell_rank=35),
    "market filter off": replace(MAIN, market_filter=False),
    "trim off": replace(MAIN, trim=False),
    "weekly decisions": replace(MAIN, weekly=True),
}
COMPARISONS = {"52 week high": replace(MAIN, ranking="high52"), "low volatility": replace(MAIN, ranking="lowvol")}

_shared = {}  # inherited by forked workers


def window(dates: list, period: str) -> tuple[int, int]:
    (year, month), end = PERIODS[period]
    first = max(i for i, d in enumerate(dates) if (d.year, d.month) == (year, month))
    last = max(i for i, d in enumerate(dates) if d <= end)
    return first, last


def fund(series: pd.Series, dates: list) -> dict:
    """An index held as a fund: yearly fee, long term tax once at the end."""
    s = series.reindex(sorted(set(series.index) | set(dates))).ffill().bfill().reindex(dates)
    days = np.array([0] + [(b - a).days for a, b in zip(dates, dates[1:])])
    growth = np.r_[1.0, s.to_numpy()[1:] / s.to_numpy()[:-1]] * (1 - FUND_FEE * days / 365)
    value = START_CASH * np.cumprod(growth)
    final = value[-1] - costs.LTCG * costs.CESS * max(value[-1] - START_CASH - costs.LTCG_EXEMPT, 0)
    years = (dates[-1] - dates[0]).days / 365.25
    return {"final": float(final), "cagr": float((final / START_CASH) ** (1 / years) - 1),
            "drawdown": float((1 - value / np.maximum.accumulate(value)).max()), "daily": value}


def _random_run(job):
    pool, seed, rate = job
    s = _shared
    out = Portfolio(s["market"], MAIN, cash_rate=rate, pool=pool, counts=s["counts"], seed=seed,
                    record=False).run(*s["window"])
    ends = [row for row, nxt in zip(out.daily, out.daily[1:]) if row[0].month != nxt[0].month] + [out.daily[-1]]
    return pool, seed, out.cagr, [(row[0], row[1]) for row in ends]


def evaluate(market, period: str, rate: float, runs=RANDOM_RUNS) -> dict:
    first, last = window(market.dates, period)
    dates = market.dates[first: last + 1]

    def simulate(params, mult=1.0, record=False):
        return Portfolio(market, params, cost_mult=mult, cash_rate=rate, record=record).run(first, last)

    results = {"main": simulate(MAIN, record=True), "double costs": simulate(MAIN, mult=2.0)}
    results |= {name: simulate(p) for name, p in PERTURBATIONS.items()}
    results |= {name: simulate(p, record=True) for name, p in COMPARISONS.items()}

    _shared.update(market=market, window=(first, last), counts=results["main"].counts)
    jobs = [(pool, seed, rate) for pool in ("top30", "all") for seed in range(runs)]
    with mp.get_context("fork").Pool() as pool:
        randoms = pool.map(_random_run, jobs, chunksize=10)

    index = fund(mk.official_total_return("Nifty 200"), dates)
    momentum = mk.official_total_return("Nifty200 Momentum 30")
    covered = len(momentum) and momentum.index.min() <= dates[0] + dt.timedelta(days=7)
    momentum = fund(momentum, dates) if covered else None

    main = results["main"]
    percentiles = {pool: float(np.percentile([r[2] for r in randoms if r[0] == pool], 95))
                   for pool in ("top30", "all")}
    beaten = sum(bool(results[n].cagr > index["cagr"]) for n in PERTURBATIONS)
    checks = {
        "1 beats Nifty 200 by 2 points a year": bool(main.cagr >= index["cagr"] + MARGIN),
        "2 worst fall no deeper than the index": bool(main.max_drawdown <= index["drawdown"]),
        "3 beats the index with costs doubled": bool(results["double costs"].cagr > index["cagr"]),
        "4 beats the index in 9 of 11 small changes": bool(beaten >= 9),
        "5 beats 95% of both random tests": bool(all(main.cagr >= v for v in percentiles.values())),
        "6 beats Momentum 30": None if momentum is None else bool(main.cagr > momentum["cagr"]),
    }
    return {
        "results": results, "randoms": randoms, "index": index, "momentum": momentum, "dates": dates,
        "summary": {
            "cash_rate": rate, "checks": checks,
            "passes": all(v for v in checks.values() if v is not None),
            "strategy": {n: {"cagr": r.cagr, "drawdown": r.max_drawdown, "final": r.final_value,
                             "trades": len(r.trades) or None} for n, r in results.items()},
            "nifty200_fund": {k: index[k] for k in ("cagr", "drawdown", "final")},
            "momentum30_fund": momentum and {k: momentum[k] for k in ("cagr", "drawdown", "final")},
            "small_changes_beating_index": beaten,
            "random_95th_percentile": percentiles,
            "random_median": {pool: float(np.median([r[2] for r in randoms if r[0] == pool]))
                              for pool in ("top30", "all")},
            "share_of_random_beaten": {pool: float(np.mean([main.cagr > r[2] for r in randoms if r[0] == pool]))
                                       for pool in ("top30", "all")},
        },
    }


def verdict(summaries: list) -> str:
    passes = [s["passes"] for s in summaries]
    return "PASS" if all(passes) else "FAIL" if not any(passes) else "UNDECIDED"


def save(market, period, evaluations):
    folder = RESULTS / period
    folder.mkdir(parents=True, exist_ok=True)
    ev = evaluations[0]  # records are kept for the 0% cash run
    for name, r in ev["results"].items():
        slug = name.replace(" ", "_")
        pd.DataFrame(r.daily, columns=["date", "value", "cash", "stocks"]).to_parquet(
            folder / f"{slug}_daily.parquet", index=False)
        if not r.trades:
            continue
        tables = {
            "trades": (r.trades, ["date", "security_id", "side", "shares", "price", "charges", "reason"]),
            "decisions": (r.decisions, ["date", "security_id", "action", "reason"]),
            "rankings": (r.rankings, ["date", "security_id", "rank", "score", "volatility", "above_average"]),
            "holdings": (r.holdings, ["date", "security_id", "shares", "close"]),
            "no_trade": (r.counterfactual, ["from_date", "date", "value_without_trades", "actual_value"]),
            "taxes": (r.taxes, ["financial_year", "gains_tax"]),
            "stale_exits": (r.stale_exits, ["date", "security_id", "price"]),
            "attribution": ([(market.ids[j], *v.values()) for j, v in r.attribution.items()],
                            ["security_id", "pnl", "dividends", "charges", "tax"]),
        }
        for table, (rows, columns) in tables.items():
            pd.DataFrame(rows, columns=columns).to_parquet(folder / f"{slug}_{table}.parquet", index=False)
    pd.DataFrame([(p, s, d, v) for p, s, _, path in ev["randoms"] for d, v in path],
                 columns=["pool", "run", "date", "value"]).to_parquet(folder / "random_monthly.parquet", index=False)
    funds = {"date": ev["dates"], "nifty200": ev["index"]["daily"]}
    if ev["momentum"]:
        funds["momentum30"] = ev["momentum"]["daily"]
    pd.DataFrame(funds).to_parquet(folder / "benchmarks_daily.parquet", index=False)


def run(period: str):
    target = RESULTS / period / "summary.json"
    if period == "locked":
        gate = RESULTS / "validate" / "summary.json"
        if not gate.exists() or json.loads(gate.read_text())["verdict"] != "PASS":
            raise SystemExit("locked test refused: validation has not passed")
        if target.exists():
            raise SystemExit(f"locked test already run once: {target}")
    market = mk.load()
    evaluations = [evaluate(market, period, rate) for rate in CASH_RATES]
    save(market, period, evaluations)
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                            cwd=Path(__file__).parent).stdout.strip()
    summary = {"period": period, "from": str(evaluations[0]["dates"][0]), "to": str(evaluations[0]["dates"][-1]),
               "run_at": dt.datetime.now().isoformat(timespec="seconds"), "code": commit, "main": asdict(MAIN),
               "verdict": "no pass mark" if period == "build" else verdict([e["summary"] for e in evaluations]),
               "at_cash": {str(e["summary"]["cash_rate"]): e["summary"] for e in evaluations}}
    target.write_text(json.dumps(summary, indent=2))
    log = pd.DataFrame([(summary["run_at"], period, name, e["summary"]["cash_rate"], r.cagr, r.max_drawdown)
                        for e in evaluations for name, r in e["results"].items()],
                       columns=["run_at", "period", "version", "cash_rate", "cagr", "drawdown"])
    path = RESULTS / "variations_log.csv"
    log.to_csv(path, mode="a", header=not path.exists(), index=False)
    report(summary)


def report(s: dict):
    print(f"\n{s['period']}: {s['from']} to {s['to']}. Verdict: {s['verdict']}")
    for rate, e in s["at_cash"].items():
        print(f"\ncash at {float(rate):.0%}")
        rows = dict(e["strategy"], **{"Nifty 200 fund": e["nifty200_fund"]})
        if e["momentum30_fund"]:
            rows["Momentum 30 fund"] = e["momentum30_fund"]
        for name, r in rows.items():
            print(f"  {name:28s} {r['cagr']:7.2%} a year   worst fall {r['drawdown']:6.1%}")
        for k, v in e["checks"].items():
            print(f"  {'pass' if v else 'n/a ' if v is None else 'FAIL'}  {k}")
        print("  random median", {k: f"{v:.2%}" for k, v in e["random_median"].items()},
              "95th", {k: f"{v:.2%}" for k, v in e["random_95th_percentile"].items()},
              "beaten", {k: f"{v:.1%}" for k, v in e["share_of_random_beaten"].items()})
