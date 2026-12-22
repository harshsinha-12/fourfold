"""Replay and extend forward paper trading, then regenerate its read-only report."""
import calendar
from dataclasses import replace
import datetime as dt
from pathlib import Path
import os
import json
from zoneinfo import ZoneInfo

import numpy as np

from . import ai, benchmarks, config as c, costs, paper_data, download
from .backtest import FUND_FEE, PERTURBATIONS, RANDOM_RUNS
from .forward import PAPER_CASH, PaperPortfolio, coarse, long_term
from .ledger import Ledger, LedgerError, digest, exclusive, stable
from .market import Params
from .together import Together

FIRST = dt.date(2026, 12, 22)
FIRST_FILL = dt.date(2026, 12, 23)
CLOCK = dt.date(2026, 12, 31)  # the 36 months count from here; the days before are a stub (Amendment 4)
V2, V1 = "Version 2 rules", "Version 1 control"
DOUBLE = "Version 2, doubled costs"
AI_NAMES = tuple(f"AI manager {i}" for i in range(1, 6))
POOL_NAMES = {"top30": "Random top 30", "all": "Random all qualifying"}
RULE = Together()
CHANGES = {
    **{label: (params, RULE) for label, params in PERTURBATIONS.items()},
    "together level 0.30": (Params(), replace(RULE, level=0.30)),
    "together level 0.50": (Params(), replace(RULE, level=0.50)),
    "group cap 20%": (Params(), replace(RULE, cap=0.20)),
    "group cap 30%": (Params(), replace(RULE, cap=0.30)),
}
PUBLIC = (V2, V1, *AI_NAMES, *paper_data.FUNDS, *POOL_NAMES.values())
MARKS = ("Nifty 200 +2 points a year", "Worst fall no deeper than Nifty 200", "Beat Nifty 200 at double costs",
         "Beat Nifty 200 in 12 of 15 small changes", "Beat 95% of both random tests", "Beat Momentum 30")
AI_MARKS = (*(MARKS[i] for i in (0, 1, 2, 4)), "Median of 5 beats v2 by 1 point a year after model costs")


def today():
    return dt.datetime.now(ZoneInfo("Asia/Kolkata")).date()


def completed(months):
    """Holding months completed, given the recorded decision dates."""
    return sum(day > CLOCK for day in months)


def period_ends(dates, t, through=None):
    day = dates[t]
    following = dates[t + 1] if t + 1 < len(dates) else day
    month = following.month != day.month or paper_data.month_confirmed(day, through)
    week = (following.isocalendar()[:2] != day.isocalendar()[:2] or (following == day and day.weekday() >= 4)
            or (through is not None and through.isocalendar()[:2] != day.isocalendar()[:2]
                and 0 < (through - day).days <= 4))
    month_end = day.replace(day=calendar.monthrange(day.year, day.month)[1])
    if following == day and not month and (month_end - day).days <= 4:
        # This may turn out to be the month's last session, which ranks the new month's stock
        # list. Sealing a weekly decision on the old list would contradict the next run.
        week = False
    return month, week


def snapshot(value, net, peak, fall):
    return {"value": float(value), "net": float(net), "return": float(net / PAPER_CASH - 1),
            "fall": float(fall), "drawdown": float(1 - value / peak)}


class Track:
    def __init__(self):
        self.peak = PAPER_CASH
        self.fall = 0.0
        self.monthly = {}
        self.latest = None

    def mark(self, value):
        self.peak = max(self.peak, value)
        self.fall = max(self.fall, 1 - value / self.peak)

    def save(self, day, value, net, month):
        self.latest = snapshot(value, net, self.peak, self.fall)
        if month:
            self.monthly[day] = self.latest


def check_entry(ledger, kind, key, data, replay=False, accept=None):
    """Seal a record, or check the rebuilt one against it. accept is the owner's reason for
    taking corrected data: the original stays and the correction is appended beside it."""
    old = ledger.entries.get((kind, key))
    revisions = 0
    while ("revision", f"{kind}/{key}/{revisions + 1}") in ledger.entries:
        revisions += 1
    if revisions:
        old = ledger.entries["revision", f"{kind}/{key}/{revisions}"]["record"]
    if old is None:
        if replay:
            raise LedgerError(f"Missing prior {kind} record for {key}")
        recorded = dt.datetime.now(ZoneInfo("Asia/Kolkata")).isoformat(timespec="seconds")
        ledger.append(kind, key, dict(data, recorded_at=recorded))
        return
    replayed = {name: value for name, value in old.items() if name != "recorded_at"}
    if accept and digest(replayed) != digest(stable(data)):
        ledger.append("revision", f"{kind}/{key}/{revisions + 1}", {
            "reason": accept, "record": data,
            "recorded_at": dt.datetime.now(ZoneInfo("Asia/Kolkata")).isoformat(timespec="seconds")})
        return
    if digest(replayed) != digest(stable(data)):
        changed = [name for name in sorted(set(replayed) | set(data))
                   if digest(replayed.get(name)) != digest(stable(data.get(name)))]
        raise LedgerError(f"Rebuilt data changed {kind} {key}: {', '.join(changed)}. Recorded ledger retained.")


def replay(m, ledger, first=FIRST, command=None, runs=RANDOM_RUNS, demo=False, through=None, accept=None):
    if first not in m.pos:
        if m.dates[-1] >= first:
            raise LedgerError(f"Missing first decision session {first}")
        if ledger.entries:
            raise LedgerError("Market data ends before the recorded paper ledger")
        return None
    i = m.pos[first]
    # The first fill is the next session, whenever it is.
    if not demo and i + 1 < len(m.dates) and (m.dates[i + 1] - first).days > 7:
        raise LedgerError(f"Expected first fill session {FIRST_FILL}; check the archive for a missing session")
    sealed = {dt.date.fromisoformat(key) for kind, key in ledger.entries if kind == "session"}
    decisions = {dt.date.fromisoformat(key) for kind, key in ledger.entries if kind == "decision"}
    weekly = {dt.date.fromisoformat(key) for kind, key in ledger.entries if kind == "weekly"}
    if (sealed | decisions | weekly) - set(m.dates[i:]):
        raise LedgerError("Previously recorded paper sessions are missing from rebuilt data")
    watermark = max(sealed, default=first)
    entries = {
        V2: PaperPortfolio(m, Params(), RULE), V1: PaperPortfolio(m, Params()),
        DOUBLE: PaperPortfolio(m, Params(), RULE, cost_mult=2),
        **{name: PaperPortfolio(m, params, rule) for name, (params, rule) in CHANGES.items()},
        **{name: PaperPortfolio(m, Params(), RULE, manager=True) for name in AI_NAMES},
        **{f"{name}, doubled costs": PaperPortfolio(m, Params(), RULE, manager=True, cost_mult=2)
           for name in AI_NAMES},
    }
    pools = {pool: [PaperPortfolio(m, Params(), RULE, pool=pool, counts=entries[V2].out.counts,
                                  seed=seed, record=False) for seed in range(runs)] for pool in POOL_NAMES}
    tracks = {name: Track() for name in entries}
    random_tracks = {pool: [Track() for p in portfolios] for pool, portfolios in pools.items()}
    monthly = []
    reports = {name: [] for name in entries}
    a = [*entries.values(), *(p for ps in pools.values() for p in ps)]

    for t in range(i, len(m.dates)):
        day = m.dates[t]
        key = str(day)
        # Calendar confirmation applies only to the latest observed session.
        month, week = period_ends(m.dates, t, through if t == len(m.dates) - 1 else None)
        if t == len(m.dates) - 1:
            month = month or day in decisions
            week = week or day in weekly
        month = month or t == i
        week_order = week or t == i
        valuation = month or t == len(m.dates) - 1
        before = [len(p.out.trades) for p in a]
        for p in a:
            p.advance(t, i, week)
        fills = [p.out.trades[n:] for p, n in zip(a, before)]
        check_entry(ledger, "session", key, {
            "fills": {name: rows for name, rows in zip(entries, fills) if rows},
            "gain_realizations": {name: [row for row in p.out.realizations if row[0] == day]
                                  for (name, p), rows in zip(entries.items(), fills)
                                  if any(row[2] == "sell" for row in rows)},
            "random_fills": digest(stable(fills[len(entries):])),
            "fund_fills": {name: {"allocation": PAPER_CASH, "basis": "first session closing TRI"}
                           for name in paper_data.FUNDS} if t == i + 1 else {},
        }, replay=day < watermark, accept=accept)

        if (day in decisions and not month) or (day in weekly and not week_order):
            raise LedgerError(f"Previously recorded decision date {key} is no longer a period end")
        if month or week_order:
            if t < 249 or not np.isfinite(m.index_price[t - 249:t + 1]).all():
                raise LedgerError(f"Missing Nifty 200 price closes for {key}; check NSE and manual_price/NIFTY 200/")
            # A recorded session may have an unsealed close awaiting the next session, or
            # may have been interrupted while writing its model responses.
            prior = day in decisions
            if day < watermark and ((month and not prior) or (week_order and day not in weekly)):
                # A newly discovered period end behind already-sealed data is a revision.
                raise LedgerError(f"New decision date inside previously processed data: {key}")
            output = {}
            for name, p in entries.items():
                if not (week_order if p.p.weekly else month):
                    continue
                if name in AI_NAMES:
                    def reply(inputs, labels, name=name):
                        return ai.request(ledger, f"{key}/{name}", inputs, command, prior, demo, labels, accept)
                    result = p.decide_paper(t, reply)
                elif p.manager:
                    base = entries[name.removesuffix(", doubled costs")]
                    result = p.decide_paper(t, proposals=base.proposals)
                else:
                    result = p.decide_paper(t)
                output[name] = result
                reports[name].append((day, result))
            if month:
                monthly.append(day)
                pool_decisions = [[p.decide_paper(t) for p in ps] for ps in pools.values()]
            else:
                pool_decisions = []
            ranking = {name: digest([(stock, rank, coarse(score), coarse(vol), above)
                                     for d, stock, rank, score, vol, above in entries[name].out.rankings if d == day])
                       for name in output}
            for name in tuple(output):
                if entries[name].p.weekly:
                    check_entry(ledger, "weekly", key, {"portfolios": {name: output.pop(name)},
                                                        "rankings": {name: ranking.pop(name)}}, accept=accept)
            if month:
                check_entry(ledger, "decision", key,
                            {"portfolios": output, "rankings": ranking,
                             "fund_decisions": {name: "buy and hold" for name in paper_data.FUNDS} if t == i else {},
                             "random_decisions": digest(stable(pool_decisions))}, accept=accept)

        for p in a:
            p.current = p.value(t)
            if p.record:
                p.out.daily[-1] = (day, p.current, p.cash, len(p.held))
        for p, track in zip(a, [*tracks.values(), *(r for rs in random_tracks.values() for r in rs)]):
            track.mark(p.current)
            if valuation:
                track.save(day, p.current, p.net_value(t), month)
    return {"entries": entries, "tracks": tracks, "random": random_tracks, "months": monthly,
            "reports": reports, "dates": m.dates[i:], "market": m}


def funds(book, bench, manual):
    results = {}
    last = book["dates"][-1]
    for name, index in paper_data.FUNDS.items():
        points, last_official = paper_data.total_return(bench, index, book["dates"], manual)
        first, *dates = book["dates"]
        first_fill = dates[0] if dates else None
        baseline = points.get(first_fill)
        track = Track()
        track.save(first, PAPER_CASH, PAPER_CASH, True)
        rows = [(first, PAPER_CASH, "cash before first fill")]
        gaps = []
        for day in dates:
            point = points.get(day)
            if not point or not baseline:
                gaps.append(day)
                continue
            annual_fee = (1 - FUND_FEE) ** ((day - first_fill).days / 365.25)
            value = PAPER_CASH * point[0] / baseline[0] * annual_fee
            gain = max(0, value - PAPER_CASH)
            long = long_term(first_fill, day)
            tax = (costs.LTCG * max(0, gain - costs.LTCG_EXEMPT) if long else costs.STCG * gain) * costs.CESS
            track.mark(value)
            rows.append((day, value, point[1]))
            if day in book["months"] or day == last:
                track.save(day, value, value - tax, day in book["months"])
        results[name] = {"track": track, "rows": rows, "gaps": gaps, "official": last_official,
                         "provisional": any(source != "official" for _, _, source in rows[1:])}
    return results


def cagr(row, first, end):
    years = (end - first).days / 365.25
    return (max(row["net"], 1) / PAPER_CASH) ** (1 / years) - 1


def score(book, references):
    t = book["tracks"]
    first, *ends = book["months"]
    months = [day for day in ends if day > CLOCK]
    index, momentum = (references[name] for name in paper_data.FUNDS)

    def too_early(keys):
        return dict.fromkeys(keys, "too early")

    early = []
    provisional = []
    for day in [d for d in ends if len(months) < 36 or d <= months[35]]:
        benchmark = index["track"].monthly.get(day)
        if benchmark and t[V2].monthly[day]["fall"] > benchmark["fall"] + 0.10:
            estimate = any(source != "official" for d, _, source in index["rows"][1:] if d <= day)
            gaps = any(d <= day for d in index["gaps"])
            (provisional if estimate or gaps else early).append(day)
    status = f"FAIL on {early[0]} (early drawdown limit)" if early else "too early"
    info = {"status": status, "v2": too_early(MARKS), "ai": too_early(AI_MARKS),
            "ai_status": "too early", "provisional_early_fail": provisional[:1], "months": len(months)}
    if len(months) < 36:
        return info
    end = months[35]
    index_row = index["track"].monthly.get(end)
    momentum_row = momentum["track"].monthly.get(end)
    if not index_row or not momentum_row or any(
            any(d <= end for d in f["gaps"]) or any(x != "official" for d, _, x in f["rows"][1:] if d <= end)
            for f in (index, momentum)):
        if not early:
            info["status"] = "awaiting official benchmark coverage"
        info["ai_status"] = "awaiting official benchmark coverage"
        info["v2"] = dict.fromkeys(MARKS, "awaiting official data")
        info["ai"] = dict.fromkeys(AI_MARKS, "awaiting official data")
        return info
    v2 = t[V2].monthly[end]
    rate = lambda row: cagr(row, first, end)
    base = rate(index_row)
    thresholds = [np.percentile([rate(r.monthly[end]) for r in pool], 95) for pool in book["random"].values()]
    wins = sum(rate(t[name].monthly[end]) > base for name in CHANGES)
    middle = sorted(AI_NAMES, key=lambda name: rate(t[name].monthly[end]))[2]
    median = t[middle].monthly[end]

    def performance(row, doubled):
        return [rate(row) >= base + 0.02, row["fall"] <= index_row["fall"],
                rate(t[doubled].monthly[end]) > base, all(rate(row) >= q for q in thresholds)]

    a, b, c_, d = performance(v2, DOUBLE)
    checks = [a, b, c_, wins >= 12, d, rate(v2) > rate(momentum_row)]
    ai_checks = [*performance(median, f"{middle}, doubled costs"), rate(median) >= rate(v2) + 0.01]
    info.update(status=status if early else ("PASS" if all(checks) else "FAIL"),
                v2=dict(zip(MARKS, ("pass" if x else "fail" for x in checks))),
                ai=dict(zip(AI_MARKS, ("pass" if x else "fail" for x in ai_checks))),
                ai_status="PASS" if all(ai_checks) else "FAIL", ai_median=middle, small_changes_won=wins)
    return info


def output_root():
    # Artifact writes can remain in the worktree while the shared NSE inputs live elsewhere.
    return Path(os.environ.get("FOURFOLD_OUTPUT", c.DATA / "fourfold")).resolve()


def monthly(root, as_of=None, offline=False, command=None, accept=None):
    from . import dashboard, site
    as_of = as_of or today()
    folder = root / "paper"
    with exclusive(folder):
        try:
            built = c.BUILT
            if offline:
                pointer = folder / "build.json"
                if pointer.exists():
                    built = folder / json.loads(pointer.read_text())["folder"]
            else:
                paper_data.incremental(as_of)
                built = paper_data.build_current(folder)
            with Ledger(folder / "ledger.sqlite") as ledger:
                if as_of < FIRST:
                    book, references = None, {}
                    if ledger.entries:
                        raise LedgerError("Today precedes the recorded paper ledger")
                else:
                    through = as_of if not offline else None
                    # The mid-month start is not a month end: counting it would swap its stock list.
                    recorded_months = {dt.date.fromisoformat(key) for kind, key in ledger.entries
                                       if kind == "decision"} - {FIRST}
                    m, bench = paper_data.load(built, FIRST, as_of, require_bundles=True,
                                              confirm_through=through, recorded_months=recorded_months)
                    if any((c.RAW / download.bhav_source(d)[1]).exists()
                           for d in download.days(m.dates[-1] + dt.timedelta(days=1), as_of)):
                        through = None
                    book = replay(m, ledger, command=command, through=through, accept=accept)
                    references = funds(book, bench, benchmarks.read_manual(c.MANUAL)) if book else {}
                dashboard.write(folder, book, references, as_of)
                site.write(folder, book, references, as_of)
        except LedgerError as error:
            dashboard.alert(folder, str(error))
            raise
    print(status(root))


def status(root):
    folder = root / "paper"
    path = folder / "ledger.sqlite"
    if not path.exists():
        return f"{'waiting for first decision' if today() < FIRST else 'waiting for first decision data'} ({FIRST})"
    with exclusive(folder), Ledger(path) as ledger:
        sessions = [key for kind, key in ledger.entries if kind == "session"]
        days = [key for (kind, key), value in ledger.entries.items()
                if kind == "decision" and V2 in value["portfolios"]]
        calls = [value for (kind, _), value in ledger.entries.items() if kind == "reply"]
        if days:
            line = (f"{len(days)} decisions | last {days[-1]} | latest session {sessions[-1]} | "
                    f"{sum(bool(x['error']) for x in calls)} AI CLI errors")
        else:
            line = f"waiting for first decision ({FIRST})"
        summary_path = folder / "status.json"
        if summary_path.exists():
            summary = json.loads(summary_path.read_text())
            line += f"\n{summary['status']} | {summary['months']} of 36 completed months"
            if summary["fund_updates"]:
                line += "\n" + "\n".join(summary["fund_updates"])
        alert = folder / "audit-alert.txt"
        if alert.exists():
            line += "\nAUDIT STOP: " + alert.read_text()
        return line + f"\nDashboard {folder / 'index.html'}"


def demo(root, month="2023-11"):
    from . import dashboard, site

    end = dt.date.fromisoformat(month + "-01")
    end = end.replace(day=calendar.monthrange(end.year, end.month)[1])
    if end.year >= 2024:
        raise ValueError("Use a demo month before 2024 to keep the locked and forward periods separate")
    month_start = end.replace(day=1)
    m, bench = paper_data.load(c.BUILT, month_start, end)
    start = max(d for d in m.dates if d < month_start)
    folder = root / "demo" / month
    with exclusive(folder), Ledger(":memory:") as ledger:
        book = replay(m, ledger, first=start, demo=True)
        references = funds(book, bench, benchmarks.read_manual(c.MANUAL))
        dashboard.write(folder, book, references, end, demo=True)
        site.write(folder, book, references, end, demo=True)
    print(folder / "index.html")
