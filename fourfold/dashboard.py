"""Static, self-contained paper dashboard. All views work from a local file."""
import html
import json
from collections import defaultdict

import numpy as np

from . import config as c, paper
from .forward import PAPER_CASH
from .ledger import canonical, stable

COLORS = ("#254f40", "#975933", "#465a76", "#8f5474", "#506758", "#5f6443",
          "#757389", "#785043", "#946a21", "#738180", "#a19a8b")
STYLE = """
:root {color-scheme:light; --ink:#242721; --muted:#625f55; --line:#dcd7c9; --paper:#faf8f1; --accent:#254f40}
* {box-sizing:border-box} body {margin:0;background:var(--paper);color:var(--ink);font:16px/1.55 system-ui,sans-serif}
main {max-width:1160px;margin:auto;padding:46px clamp(18px,5vw,70px) 72px}
header {border-bottom:2px solid var(--ink);padding-bottom:22px;margin-bottom:22px}
h1,h2,h3 {font-family:Georgia,serif;font-weight:400;line-height:1.12;margin:0 0 .6em}
h1 {font-size:clamp(3rem,10vw,6rem);letter-spacing:-.055em} h2 {font-size:2.35rem} h3 {font-size:1.4rem}
nav {display:flex;flex-wrap:wrap;gap:1.2rem;margin-bottom:2.2rem} a {color:var(--accent);text-underline-offset:4px}
section {margin:2.6rem 0;scroll-margin-top:1rem} article {padding:1.35rem 0;border-top:1px solid var(--line)}
p {margin:.4rem 0 .9rem} .sub,small,figcaption {color:var(--muted)} .status {font-weight:600;color:var(--accent)}
.alert {background:#f4e2d6;border-left:3px solid #9a4f2b;padding:12px 16px}
.table {overflow:auto;margin:.75rem 0 1rem} table {border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
th,td {text-align:left;padding:.45rem .7rem;border-bottom:1px solid var(--line);vertical-align:top}
th {font-size:.82rem;font-weight:650} td:first-child,th:first-child {padding-left:0}
figure {margin:1.2rem 0 1.6rem} svg {width:100%;height:auto;display:block} svg text {font:12px system-ui;fill:var(--muted)}
figcaption {font-size:.85rem} .legend {display:flex;gap:.3rem 1rem;flex-wrap:wrap;color:var(--muted);font-size:.83rem}
.legend span::before {content:'';display:inline-block;width:.8rem;height:2px;background:var(--series);vertical-align:middle;margin-right:.45rem}
.cols {display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,420px),1fr));column-gap:26px}
details {padding:.75rem 0;border-bottom:1px solid var(--line)} summary {cursor:pointer;font-weight:550}
.negative {color:#9a4f2b} footer {margin-top:3rem;border-top:1px solid var(--line);padding-top:1rem}
@media(max-width:600px) {
  main {padding-top:30px} th,td {padding-right:.5rem;font-size:.86rem} nav {gap:.8rem}
  .wide-stat th:nth-child(3),.wide-stat td:nth-child(3) {display:none}
}
"""


def safe(value):
    return html.escape(str(value), quote=True).replace(chr(8212), " - ")


def money(value):
    """Rupees with Indian digit grouping: 287386 -> ₹2,87,386."""
    digits = f"{abs(value):.0f}"
    head, tail = digits[:-3], digits[-3:]
    while head:
        head, tail = head[:-2], head[-2:] + "," + tail
    return ("-" if value < 0 and digits != "0" else "") + "₹" + tail


def pct(value):
    return f"{value:.1%}"


def table(headers, rows, class_name=""):
    return (f'<div class="table {class_name}"><table><thead><tr>' + "".join(f"<th scope='col'>{safe(x)}</th>" for x in headers)
            + "</tr></thead><tbody>" + "".join("<tr>" + "".join(f"<td>{safe(x)}</td>" for x in row) + "</tr>"
                                             for row in rows) + "</tbody></table></div>")


def detail(title, content):
    return f"<details><summary>{safe(title)}</summary>{content}</details>"


def chart(title, series, method, months, format_y=pct, scatter=False):
    series = {name: rows for name, rows in series.items() if rows}
    if not series:
        return ""
    xvals = sorted({x for vals in series.values() for x, _ in vals})
    is_date = hasattr(xvals[0], "toordinal")
    convert = (lambda x: x.toordinal()) if is_date else float
    xlow, xhigh = convert(xvals[0]), convert(xvals[-1])
    values = [y for rows in series.values() for _, y in rows]
    low, high = min(values), max(values)
    if low == high:
        pad = abs(low) * .03 or .01
        low, high = low - pad, high + pad

    def xy(x, y):
        return (64 + 716 * (convert(x) - xlow) / (xhigh - xlow or 1),
                198 - 175 * (y - low) / (high - low))

    grids = []
    for i in range(5):
        y = 198 - 175 * i / 4
        grids.append(f'<path d="M64 {y}H780" stroke="#dcd7c9"/><text x="58" y="{y + 4}" text-anchor="end">'
                     f'{safe(format_y(low + (high - low) * i / 4))}</text>')
    xlabels = [xvals[0], xvals[-1]] if len(xvals) > 1 else [xvals[0]]
    for x in xlabels:
        xpos, _ = xy(x, low)
        label = str(x) if is_date else pct(x)
        grids.append(f'<text x="{xpos}" y="220" text-anchor="{"start" if x == xvals[0] else "end"}">'
                     f'{safe(label)}</text>')
    lines, legend = [], []
    for i, (name, rows) in enumerate(series.items()):
        color = "#946a21" if name == "Momentum 30 fund" else COLORS[i % len(COLORS)]
        points = [xy(x, y) for x, y in rows]
        if scatter or len(points) == 1:
            for x, y in points:
                lines.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="4" fill="{color}"><title>{safe(name)}'
                             f'</title></circle>')
        else:
            points = " ".join(f"{x:.2f},{y:.2f}" for x, y in points)
            dash = ' stroke-dasharray="5 4"' if name == "Momentum 30 fund" else ""
            lines.append(f'<polyline points="{points}" stroke="{color}" stroke-width="1.8" fill="none"{dash}/>')
        legend.append(f'<span style="--series:{color}">{safe(name)}</span>')
    return (f'<figure><h3>{safe(title)}</h3><svg viewBox="0 0 800 230" role="img" aria-label="{safe(title)}">'
            + "".join(grids + lines) + '</svg><div class="legend">' + "".join(legend)
            + f'</div><figcaption>{safe(method)} · {months} completed months</figcaption></figure>')


def history():
    rows, marks = [], []
    for period in ("build", "validate", "locked"):
        path = c.DATA / "results" / period / "summary.json"
        if not path.exists():
            continue
        saved = json.loads(path.read_text())
        for rate, results in saved["at_cash"].items():
            rows.append((period.title(), saved["from"], saved["to"], pct(float(rate)),
                         pct(results["strategy"]["main"]["cagr"]), pct(results["nifty200_fund"]["cagr"]),
                         pct(results["momentum30_fund"]["cagr"]) if results["momentum30_fund"] else "Unavailable",
                         pct(results["strategy"]["main"]["drawdown"]), saved["verdict"].upper()))
            if period == "locked":
                marks.extend((pct(float(rate)), label, "Pass" if result else "Fail")
                             for label, result in results["checks"].items())
    return ('<section id="history"><h2>Version 1 history</h2>'
            '<p class="alert"><strong>Locked test verdict: FAIL.</strong> Recorded 21 Dec 2026 under the frozen v1 rules.</p>'
            '<p>Annual returns after costs and tax. This history used ₹2,00,000 and is separate from forward paper trading.</p>'
            + (table(("Period", "From", "Through", "Cash yield", "Rules", "Nifty 200", "Momentum 30", "Worst fall",
                      "Verdict"), rows) if rows else "<p>Historical result files unavailable in this data folder.</p>")
            + (detail("Locked test pass marks", table(("Cash yield", "Mark", "Result"), marks)) if marks else "")
            + "</section>")


def median(track_list, day=None):
    rows = [t.latest if day is None else t.monthly.get(day) for t in track_list]
    rows = [r for r in rows if r is not None]
    return sorted(rows, key=lambda r: r["net"])[len(rows) // 2] if rows else None


def growth_drawdown(series, count):
    falls = {}
    for name, points in series.items():
        peak, rows = PAPER_CASH, []
        for day, value in points:
            peak = max(peak, value)
            rows.append((day, value / peak - 1))
        falls[name] = rows
    return (chart("Growth", series, "Daily marked value. Random tests use the median monthly run.", count, money)
            + chart("Below the peak", falls, "Decline from each prior peak. Random paths are sampled monthly.", count))


def rank_follow(book, portfolio):
    m = book["market"]
    months = book["months"]
    rankings = defaultdict(list)
    for day, stock, rank, *_ in portfolio.out.rankings:
        rankings[day].append((stock, rank))
    idcol = {name: j for j, name in enumerate(m.ids)}
    top, rest = [], []
    for a, b in zip(months, months[1:]):
        values = [(rank, m.total[m.pos[b], idcol[name]] / m.total[m.pos[a], idcol[name]] - 1)
                  for name, rank in rankings[a]]
        for target, mask in ((top, lambda r: r <= 15), (rest, lambda r: r > 15)):
            sample = [v for r, v in values if mask(r) and np.isfinite(v)]
            if sample:
                target.append((b, float(np.mean(sample))))
    return chart("Ranking and next-month returns", {"Top 15": top, "Other ranked stocks": rest},
                 "Equal-weight stock total returns to the next decision, without costs.", paper.completed(months))


def monthly_grid(track, months):
    rows = []
    for a, b in zip(months, months[1:]):
        if a in track.monthly and b in track.monthly:
            rows.append((b.strftime("%b %Y"), pct(track.monthly[b]["net"] / max(1, track.monthly[a]["net"]) - 1)))
    return table(("Month", "After-cost and tax return"), rows) if rows else ""


def portfolio_view(book, name, references):
    p = book["entries"][name]
    symbol_of = lambda stock: getattr(p.m, "names", {}).get(stock, stock)
    count = paper.completed(book["months"])
    track = book["tracks"][name]
    last = book["dates"][-1]
    hold = [(symbol, n, close) for day, symbol, n, close in p.out.holdings if day == last]
    sectors, attr_sector = defaultdict(float), defaultdict(float)
    idcol = {id_: j for j, id_ in enumerate(p.m.ids)}
    mark = dict((s, n * close) for s, n, close in hold)
    for s, value in mark.items():
        sectors[p.m.sector[idcol[s]] or "Unclassified"] += value
    attr = []
    for j, data in p.out.attribution.items():
        stock = p.m.ids[j]
        profit = mark.get(stock, 0) + data["pnl"] + data["dividends"] - data["charges"] - data["tax"]
        attr.append((stock, profit, data["charges"], data["tax"]))
        attr_sector[p.m.sector[j] or "Unclassified"] += profit
    nav = p.current
    groups = [(str(day), pct(row["largest"]["weight"]), ", ".join(map(symbol_of, row["largest"]["stocks"])) or "Cash")
              for day, row in book["reports"][name] if row["largest"]]
    decisions = [(day, stock or "", action, reason) for day, stock, action, reason in reversed(p.out.decisions)]
    for day, data in book["reports"][name]:
        decisions.extend((day, "", "note", note) for note in data["notes"])
        decisions.extend((day, stock, "AI rationale", reason) for stock, reason in data["reasons"].items())
    decisions.sort(key=lambda row: row[0], reverse=True)
    decisions = [(day, symbol_of(stock), action, reason) for day, stock, action, reason in decisions]
    trades = [(d, symbol_of(s), a, n, money(price), money(fee), why) for d, s, a, n, price, fee, why in reversed(p.out.trades)]
    counter = [(day, actual - no_trade) for _, day, no_trade, actual in p.out.counterfactual]
    index = references["Nifty 200 fund"]["track"]
    rolling = []
    for start, end in zip(book["months"], book["months"][12:]):
        if start in index.monthly and end in index.monthly:
            fund = index.monthly[end]["net"] / index.monthly[start]["net"]
            value = track.monthly[end]["net"] / max(1, track.monthly[start]["net"])
            rolling.append((end, value - fund))
    return (f'<article><h3>{safe(name)}</h3>'
            f'<p>Cash {money(p.cash)} · Charges {money(sum(x[2] for x in attr))} · Tracked tax '
            f'{money(sum(x[3] for x in attr))} · Model costs {money(p.model_cost)}</p>'
            + ('<p class="sub">No stock holdings at this close.</p>' if not hold else '<div class="cols">'
               + table(("Stock", "Shares", "Weight"), [(symbol_of(s), n, pct(n * close / nav)) for s, n, close in hold])
               + table(("Sector", "Weight"), [(s, pct(v / nav)) for s, v in sorted(sectors.items())]) + '</div>')
            + (detail("Largest together group at each decision", table(("Date", "Weight at decision close", "Stocks"),
                                                                      reversed(groups))) if groups else "")
            + detail(f"Trades ({len(trades)})", table(("Date", "Stock", "Side", "Shares", "Fill", "Charges", "Reason"),
                                                     trades) if trades else "<p>Waiting for fills.</p>")
            + (detail("Realised gains for financial-year tax",
                      table(("Date", "Stock", "Shares", "Tax basis", "Gain", "Term"),
                            [(d, symbol_of(s), n, money(basis), money(gain), "Long" if long else "Short")
                             for d, s, n, basis, gain, long in reversed(p.out.realizations)]))
               if p.out.realizations else "")
            + detail("Decisions and reasons", table(("Date", "Stock", "Action", "Reason"), decisions))
            + detail("Return and attribution",
                     monthly_grid(track, book["months"]) +
                     chart("Trading against holding", {"Actual minus holding": counter},
                           "Difference in after-cost and tax rupees at each decision.", count, money) +
                     chart("Rolling one-year lead", {"Lead over Nifty 200": rolling},
                           "Difference in after-cost and tax returns over 12 decisions.", count) +
                     rank_follow(book, p) +
                     '<p>Attribution uses marked holdings, sales, purchases, dividends, booked charges and tracked tax.</p>'
                     + table(("Stock", "Contribution", "Charges", "Tracked tax"),
                             [(symbol_of(s), money(v), money(f), money(t)) for s, v, f, t in sorted(attr, key=lambda r: -r[1])])
                     + table(("Sector", "Contribution"), [(s, money(v)) for s, v in sorted(attr_sector.items())]))
            + '</article>')


def write_file(path, text):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def alert(folder, reason):
    write_file(folder / "audit-alert.txt", reason)
    index = folder / "index.html"
    if index.exists():
        previous = index.read_text()
        banner = '<p class="alert">Audit stopped. This dashboard shows the last published run. ' + safe(reason) + '</p>'
        write_file(index, previous.replace("<main>", "<main>" + banner, 1))


def evidence(folder, book, refs):
    out = {"scope": "forward paper trading", "dates": book["dates"], "decisions": book["reports"],
           "sectors": dict(zip(book["market"].ids, book["market"].sector)),
           "funds": {name: data["rows"] for name, data in refs.items()},
           "random_monthly": {pool: [{str(d): x for d, x in t.monthly.items()} for t in tracks]
                              for pool, tracks in book["random"].items()},
           "portfolios": {}}
    for name, p in book["entries"].items():
        out["portfolios"][name] = {
            "daily": p.out.daily, "trades": p.out.trades, "holdings": p.out.holdings, "rankings": p.out.rankings,
            "no_trade": p.out.counterfactual, "taxes": p.out.taxes, "gain_realizations": p.out.realizations,
            "stopped_trading": p.out.stale_exits,
            "attribution": {p.m.ids[j]: v for j, v in p.out.attribution.items()},
            "after_cost_and_tax_monthly": {str(d): x for d, x in book["tracks"][name].monthly.items()},
        }
    write_file(folder / "evidence.json", canonical(stable(out)))


def write(folder, book, refs, as_of, demo=False):
    title = "Fourfold · DEMO" if demo else "Fourfold"
    header = (f'<header><p class="sub">{"HISTORICAL DEMO · PAPER MONEY" if demo else "PAPER TRADING · INDIA"}</p>'
              f'<h1>{title}</h1><p class="sub">Report date {as_of} · Starting capital {money(PAPER_CASH)} per portfolio</p></header>')
    nav = ('<nav aria-label="Views"><a href="#compare">Compare</a><a href="#portfolios">Portfolios</a>'
           '<a href="#checks">Pass marks</a><a href="#history">V1 history</a></nav>')
    if book is None:
        content = ('<section id="compare"><h2>Waiting for first decision</h2>'
                   f'<p>First decision {paper.FIRST} · First planned fill {paper.FIRST_FILL}</p>'
                   + table(("Portfolio", "Starting value", "Return after costs and tax", "Worst fall"),
                           [(name, money(PAPER_CASH), "Pending", "Pending") for name in paper.PUBLIC])
                   + '</section><section id="portfolios"><h2>Portfolios</h2><p>Holdings, trades and reasons will appear '
                   'after the first decision and fills.</p></section><section id="checks"><h2>Pass marks</h2>'
                   '<p class="status">too early · 0 of 36 completed months</p>'
                   + table(("Version 2 pass mark", "Status"), [(mark, "too early") for mark in paper.MARKS])
                   + table(("AI pass mark", "Status"), [(mark, "too early") for mark in paper.AI_MARKS])
                   + '<p class="sub">Early fail if v2 falls more than 10 percentage points deeper than Nifty 200 '
                   'at a month end.</p></section>')
        if folder.name == "paper":
            manual = paper.benchmarks.read_manual(c.MANUAL)
            coverage = []
            for name, index in paper.paper_data.FUNDS.items():
                latest = manual.loc[manual["index_name"] == index, "date"].max()
                if not hasattr(latest, "year") or latest < as_of:
                    coverage.append(f"<p>{safe(name)} · Add the Total Returns Index CSV for missing sessions to "
                                    f"<code>manual/{safe(index.upper())}/</code>.</p>")
            content += "".join(coverage)
    else:
        content = populated(book, refs, demo)
        if not demo:
            evidence(folder, book, refs)
    page = (f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width,initial-scale=1"><title>{title}</title><style>{STYLE}</style><body><main>'
            + header + nav + content + history()
            + '<footer><small>Fourfold · Indian equities · Paper money</small></footer></main></body></html>')
    write_file(folder / "index.html", page)
    if not demo:
        summary = {"status": "too early", "months": 0, "fund_updates": []}
        if book is not None:
            result = paper.score(book, refs)
            summary.update(status=result["status"], months=result["months"])
            summary["fund_updates"] = [
                "Add missing Total Returns Index CSV sessions to manual/" + paper.paper_data.FUNDS[name].upper() + "/"
                for name, data in refs.items() if data["provisional"] or data["gaps"]]
        write_file(folder / "status.json", canonical(summary))
    (folder / "audit-alert.txt").unlink(missing_ok=True)


def populated(book, refs, demo):
    months = book["months"]
    count = len(months) - 1
    report = paper.score(book, refs) if not demo else None
    if report:
        check = (f'<p class="status">{safe(report["status"])} · {count} of 36 completed months</p>'
                 + table(("Version 2 pass mark", "Status"), report["v2"].items())
                 + f'<p class="status">AI manager · {safe(report["ai_status"])}</p>'
                 + table(("AI pass mark", "Status"), report["ai"].items()))
        if report["provisional_early_fail"]:
            check += '<p class="alert">Provisional early drawdown breach. Official Nifty 200 TRI is needed.</p>'
        for threshold in (3, 12):
            if count >= threshold:
                check += (f'<p>{threshold}-month check · Recorded decisions and fills replayed without differences. '
                          'Review the reasons and fills against the frozen rules.</p>')
    else:
        check = '<p class="alert">DEMO · Historical snapshot through one month. No forward verdict or model calls.</p>'

    metrics, paths = {}, {}
    for name in paper.PUBLIC:
        if name in book["entries"]:
            metrics[name] = book["tracks"][name].latest
            paths[name] = [(d, v) for d, v, *_ in book["entries"][name].out.daily]
        elif name in refs:
            data = refs[name]
            metrics[name] = data["track"].latest if data["rows"][-1][0] == book["dates"][-1] else None
            paths[name] = [(d, v) for d, v, _ in data["rows"]]
        else:
            pool = next(p for p, label in paper.POOL_NAMES.items() if label == name)
            paths[name] = [(d, median(book["random"][pool], d)["value"]) for d in months]
            metrics[name] = median(book["random"][pool])
    rows = [(name, money(r["value"]), money(r["net"]), pct(r["return"]), pct(r["fall"])) if r else
            (name, "Awaiting data", "", "", "")
            for name, r in sorted(metrics.items(), key=lambda item: -item[1]["net"] if item[1] else float("inf"))]
    scat = {name: [(r["fall"], r["return"])] for name, r in metrics.items() if r}
    markers = ""
    for pool, tracks in book["random"].items():
        ranks = {}
        for name, track in book["tracks"].items():
            if name in paper.PUBLIC:
                ranks[name] = [(d, np.mean([r.monthly[d]["net"] <= track.monthly[d]["net"] for r in tracks]))
                               for d in months]
        label = paper.POOL_NAMES[pool]
        markers += chart(f"Percentile against {label.lower()}", ranks,
                         "Share of the 1,000 runs with an equal or lower after-tax value.", count)
        markers += chart(f"{label} spread", {str(q) + "th percentile": [
            (d, float(np.percentile([t.monthly[d]["net"] for t in tracks], q))) for d in months]
            for q in (5, 25, 50, 75, 95)}, "Month-end distribution of whole portfolios after costs and tax.", count, money)

    changes = []
    for name in [paper.DOUBLE, *paper.CHANGES]:
        r = book["tracks"][name].latest
        changes.append((name, money(r["net"]), pct(r["return"]), pct(r["fall"])))
    fund_views = ""
    for name, data in refs.items():
        last_point = data["rows"][-1]
        official = data["official"] or "none"
        path = "manual/" + paper.paper_data.FUNDS[name].upper() + "/"
        method = ("Uses price + yield proxy for some sessions." if data["provisional"] else "Official TRI where held.")
        latest = "Waiting for the first fund fill." if len(data["rows"]) == 1 else f"Latest level through {last_point[0]}."
        if data["gaps"]:
            method += f" {len(data['gaps'])} sessions missing."
        action = (f"<p>Add the missing Total Returns Index CSV sessions to <code>{safe(path)}</code>.</p>"
                  if data["gaps"] or data["provisional"] else "")
        fund_views += (f'<article><h3>{safe(name)}</h3><p>{safe(method)} {safe(latest)} Official CSV through '
                       f'{safe(official)}. Fee 0.3% a year, with tax on hypothetical exit.</p>{action}'
                       + monthly_grid(data["track"], months) + '</article>')
    return (
        '<section id="compare"><h2>Compare</h2><p class="sub">Latest valuation '
        f'{safe(book["dates"][-1])} · Ranked by value after exit costs and tax. Random results show the median run.</p>'
        + table(("Portfolio", "Value", "After exit costs and tax", "Return after costs and tax", "Worst fall"), rows,
                "wide-stat")
        + growth_drawdown(paths, count) + '</section><section id="checks"><h2>Pass marks</h2>' + check
        + detail("Small changes and doubled costs", table(("Test", "After-tax value", "Return", "Worst fall"), changes))
        + '</section><section id="portfolios"><h2>Portfolios</h2>'
        + "".join(portfolio_view(book, name, refs) for name in (paper.V2, paper.V1, *paper.AI_NAMES))
        + fund_views + '</section><section id="random"><h2>Random tests and risk</h2>' + markers
        + chart("Risk and return", scat, "Horizontal axis is worst peak-to-trough fall. Vertical axis is after-tax return.",
                count, scatter=True) + '</section>')
