"""The small JSON file the website reads: standings, wealth paths, holdings and AI reasons."""
import numpy as np

from . import paper
from .forward import PAPER_CASH
from .ledger import canonical, stable


def contender(key, name, kind, row, path):
    return {"key": key, "name": name, "kind": kind, "value": row["value"], "net": row["net"],
            "return": row["return"], "fall": row["fall"], "path": [[str(d), round(float(v), 2)] for d, v in path]}


def marks(labels, results):
    return [{"label": label, "result": results[label]} for label in labels]


def waiting(as_of):
    return {"waiting": True, "as_of": str(as_of), "first": str(paper.FIRST), "capital": PAPER_CASH,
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
        path = [(d, np.median([t.monthly[d]["value"] for t in tracks])) for d in months]
        path.append((book["dates"][-1], np.median([t.latest["value"] for t in tracks])))
        rows.append(contender(pool, paper.POOL_NAMES[pool].lower(), "luck", latest, path))
    everyone = [t for tracks in book["random"].values() for t in tracks]
    band = []
    for day in [*months, book["dates"][-1]]:
        values = [t.latest["value"] if day == book["dates"][-1] else t.monthly[day]["value"] for t in everyone]
        band.append([str(day), *(round(float(x), 2) for x in np.percentile(values, (5, 95)))])

    holder = book["entries"][paper.V2]
    held = [(symbol(s), n * close) for day, s, n, close in holder.out.holdings if day == book["dates"][-1]]
    reports = book["reports"][middle]
    actions = []
    if reports:
        day, result = reports[-1]
        actions = [{"date": str(day), "action": side, "stock": symbol(stock), "reason": reason}
                   for side, stock, _, _, reason in result["orders"]]
    return {"waiting": False, "as_of": str(book["dates"][-1]), "first": str(paper.FIRST), "capital": PAPER_CASH,
            "months": max(0, len(months) - 1), "status": report["status"] if report else "demo",
            "contenders": sorted(rows, key=lambda r: -r["net"]), "band": band,
            "holdings": sorted(({"stock": s, "weight": value / holder.current} for s, value in held),
                               key=lambda h: -h["weight"]),
            "actions": actions,
            "marks": marks(paper.MARKS, report["v2"] if report else dict.fromkeys(paper.MARKS, "too early"))}


def write(folder, book, refs, as_of, demo=False):
    report = paper.score(book, refs) if book and not demo else None
    data = build(book, refs, as_of, report)
    data["demo"] = demo
    (folder / "site.json").write_text(canonical(stable(data)), encoding="utf-8")
