"""The small JSON file the website reads: standings, wealth paths, luck, risk, holdings and AI reasons."""
import datetime as dt
import math
from zoneinfo import ZoneInfo

import numpy as np

from . import paper
from .forward import PAPER_CASH
from .ledger import canonical, stable


def contender(key, name, kind, row, path):
    return {"key": key, "name": name, "kind": kind, "value": row["value"], "net": row["net"],
            "return": row["return"], "fall": row["fall"], "path": [[str(d), round(float(v), 2)] for d, v in path]}


def marks(labels, results):
    return [{"label": label, "result": results[label]} for label in labels]


MIN_DAYS, BLOCK, RESAMPLES = 63, 21, 2000  # about 3 months before risk figures mean anything


def now():
    """When the run finished. The site warns when this gets old."""
    return dt.datetime.now(ZoneInfo("Asia/Kolkata")).isoformat(timespec="seconds")


def risk(path, bench):
    """Yearly volatility, beta, and the lead over the index so far with a 90% range.

    The range resamples whole months of paired daily returns (circular block bootstrap), so it shows
    how far the lead could have landed by chance. It is rough: it assumes the future resembles the sample.
    """
    index = dict(bench)
    days = [d for d, _ in path if d in index]
    out = dict.fromkeys(("volatility", "beta", "lead", "low", "high"))
    if len(days) <= MIN_DAYS:
        return out
    values = dict(path)
    r, b = (np.diff([series[d] for d in days]) / np.array([series[d] for d in days])[:-1]
            for series in (values, index))
    n = len(r)
    starts = np.random.default_rng(0).integers(0, n, (RESAMPLES, math.ceil(n / BLOCK)))
    picks = ((starts[:, :, None] + np.arange(BLOCK)) % n).reshape(RESAMPLES, -1)[:, :n]
    lead = lambda i: np.prod(1 + r[i], axis=-1) - np.prod(1 + b[i], axis=-1)
    low, high = np.percentile(lead(picks), (5, 95))
    out.update(volatility=float(r.std(ddof=1) * math.sqrt(252)),
               beta=float(np.cov(r, b)[0, 1] / b.var(ddof=1)) if b.var() > 0 else None,
               lead=float(lead(np.arange(n))), low=float(low), high=float(high))
    return out


def beaten(book):
    """[date, share of top-30 random runs below rules v2, share of any-stock runs below it], after tax."""
    mine = book["tracks"][paper.V2]
    days = [*book["months"][1:]]
    if book["dates"][-1] not in days:
        days.append(book["dates"][-1])
    rows = []
    for day in days:
        at = lambda t: (t.latest if day == book["dates"][-1] else t.monthly[day])["net"]
        rows.append([str(day), *(float(np.mean([at(t) < at(mine) for t in tracks]))
                                 for tracks in book["random"].values())])
    return rows


def waiting(as_of):
    return {"waiting": True, "run_at": now(), "as_of": str(as_of), "first": str(paper.FIRST), "capital": PAPER_CASH,
            "months": 0, "status": "too early", "contenders": [], "marks": marks(paper.MARKS, dict.fromkeys(paper.MARKS, "too early"))}


def build(book, refs, as_of, report):
    if book is None:
        return waiting(as_of)
    m, months = book["market"], book["months"]
    symbol = lambda stock: getattr(m, "names", {}).get(stock, stock)

    def portfolio(name):
        return [(d, v) for d, v, *_ in book["entries"][name].out.daily]

    middle = sorted(paper.AI_NAMES, key=lambda n: book["tracks"][n].latest["net"])[len(paper.AI_NAMES) // 2]
    rows = [contender("rules", "rules v2", "rules", book["tracks"][paper.V2].latest, portfolio(paper.V2)),
            contender("ai", "ai, median of 5", "ai", book["tracks"][middle].latest, portfolio(middle)),
            contender("v1", "rules v1", "rules", book["tracks"][paper.V1].latest, portfolio(paper.V1))]
    for name, data in refs.items():
        if data["rows"][-1][0] == book["dates"][-1]:
            rows.append(contender(name, name.lower(), "index", data["track"].latest,
                                  [(d, v) for d, v, _ in data["rows"]]))
    for pool, tracks in book["random"].items():
        latest = sorted((t.latest for t in tracks), key=lambda r: r["net"])[len(tracks) // 2]
        path = [(d, np.median([t.monthly[d]["value"] for t in tracks])) for d in months if d != book["dates"][-1]]
        path.append((book["dates"][-1], np.median([t.latest["value"] for t in tracks])))
        rows.append(contender(pool, paper.POOL_NAMES[pool].lower(), "luck", latest, path))
    everyone = [t for tracks in book["random"].values() for t in tracks]
    band = []
    for day in dict.fromkeys([*months, book["dates"][-1]]):  # once, when the latest day is a decision day
        values = [t.latest["value"] if day == book["dates"][-1] else t.monthly[day]["value"] for t in everyone]
        band.append([str(day), *(round(float(x), 2) for x in np.percentile(values, (5, 95)))])

    runs = [contender(n, f"run {i}", "ai", book["tracks"][n].latest, portfolio(n))
            for i, n in enumerate(paper.AI_NAMES, 1)]
    index = next((row["path"] for row in rows if row["key"] == "Nifty 200 fund"), None)
    risks = [{"name": row["name"], "key": row["key"], **risk(row["path"], index)}
             for row in rows if index and row["kind"] != "luck"]
    holder = book["entries"][paper.V2]
    held = [(symbol(s), n * close) for day, s, n, close in holder.out.holdings if day == book["dates"][-1]]
    reports = book["reports"][middle]
    actions = []
    if reports:
        day, result = reports[-1]
        actions = [{"date": str(day), "action": side, "stock": symbol(stock), "reason": reason}
                   for side, stock, _, _, reason in result["orders"]]
    return {"waiting": False, "run_at": now(), "luck": beaten(book), "runs": runs, "risk": risks, "as_of": str(book["dates"][-1]), "first": str(paper.FIRST), "capital": PAPER_CASH,
            "months": paper.completed(months), "status": report["status"] if report else "demo",
            "contenders": sorted(rows, key=lambda r: -r["net"]), "band": band,
            "holdings": sorted(({"stock": s, "weight": value / holder.current} for s, value in held),
                               key=lambda h: -h["weight"]),
            "actions": actions, "portfolios": portfolios(book, middle),
            "marks": marks(paper.MARKS, report["v2"] if report else dict.fromkeys(paper.MARKS, "too early"))}


def portfolios(book, middle):
    """What each stock-picking portfolio owns at the latest close, and what it has ordered for the next open."""
    m = book["market"]
    t = m.pos[book["dates"][-1]]
    symbol = lambda j: getattr(m, "names", {}).get(m.ids[j], m.ids[j])
    listed = [(paper.V2, "rules v2", "rules"), (paper.V1, "rules v1", "v1"),
              *((name, f"ai run {i}", "ai") for i, name in enumerate(paper.AI_NAMES, 1))]
    out = []
    for name, label, key in listed:
        p = book["entries"][name]
        total = p.current
        bought = {stock: reason for _, stock, side, *_, reason in p.out.trades if side == "buy"}
        sells = {o.j: o for o in p.orders if o.side == "sell"}
        rows = []
        for j, position in p.held.items():
            value = position.shares * m.last[t, j]
            order = sells.get(j)
            rows.append({"stock": symbol(j), "status": "to sell" if order else "held", "shares": int(position.shares),
                         "value": value, "weight": value / total,
                         "reason": order.reason if order else bought.get(m.ids[j], "")})
        rows += [{"stock": symbol(o.j), "status": "to buy", "shares": None, "value": o.amount,
                  "weight": o.amount / total, "reason": o.reason} for o in p.orders if o.side == "buy"]
        out.append({"name": label, "key": key, "kind": "ai" if key == "ai" else "rules", "middle": name == middle,
                    "value": total, "cash": 1 - sum(r["weight"] for r in rows if r["status"] != "to buy"),
                    "rows": sorted(rows, key=lambda r: (-r["weight"], r["stock"]))})
    return out


def write(folder, book, refs, as_of, demo=False):
    report = paper.score(book, refs) if book and not demo else None
    data = build(book, refs, as_of, report)
    data["demo"] = demo
    (folder / "site.json").write_text(canonical(stable(data)), encoding="utf-8")
