"""Checks on the built data. Writes data/built/validation.json and prints it.

1. Index rebuild (2010 to mid 2013): NSE's own daily index weights times our adjusted returns,
   compared with the official index close. Raw returns are shown alongside as the control.
2. Known events: the adjusted return across every split and bonus should be an ordinary day.
3. Unexplained jumps: large one-day total return moves left after all recorded actions.
4. Membership proxy: overlap with every official list we do have.
5. Benchmarks: five year CAGR against NSE's published factsheet figures.
"""
import datetime as dt
import json

import numpy as np
import pandas as pd

from . import config as c, membership

REBUILD = ("Nifty 50", "Nifty 100", "Nifty 500")
# Total return, five years to 30 Nov 2026, from the NSE Indices factsheets quoted in the handoff.
FACTSHEET = {"Nifty 200": 11.51, "Nifty200 Momentum 30": 10.09}


def load(name):
    return pd.read_parquet(c.BUILT / f"{name}.parquet")


def rebuild_index(weights, returns, official):
    """weights: date, security_id, weight. returns: date x security_id. official: close by date.

    Day t index return = sum of weight at t-1 times the stock return at t.
    """
    wide = weights.pivot_table(index="date", columns="security_id", values="weight", aggfunc="sum")
    cal = [d for d in returns.index if d in official.index]
    out, covered = {}, []
    for prev, day in zip(cal, cal[1:]):
        if prev not in wide.index:
            continue
        w = wide.loc[prev].dropna()
        r = returns.loc[day].reindex(w.index)
        have = r.notna()
        if not have.any():
            continue
        covered.append(w[have].sum() / w.sum())
        out[day] = ((w[have] * r[have]).sum() / w[have].sum(), official[day] / official[prev] - 1)
    res = pd.DataFrame.from_dict(out, orient="index", columns=["rebuilt", "official"])
    return res, float(np.mean(covered)) if covered else 0.0


def rebuild_stats(res):
    diff = res["rebuilt"] - res["official"]
    years = len(res) / 250
    growth = (1 + res).prod()
    return {"days": len(res), "correlation": round(float(res.corr().iloc[0, 1]), 5),
            "tracking_error_pct_annual": round(float(diff.std() * 250 ** 0.5 * 100), 3),
            "cagr_gap_pct": round(float((growth["rebuilt"] ** (1 / years) - growth["official"] ** (1 / years)) * 100), 3),
            "days_off_by_over_25bp": int((diff.abs() > 0.0025).sum())}


def run():
    prices, adjusted, events = load("prices"), load("adjusted"), load("corporate_actions")
    weights, bench, members = load("index_weights"), load("benchmarks"), load("membership")
    securities, unparsed = load("securities"), load("unparsed_actions")
    report = {}

    report["coverage"] = {
        "first_date": str(prices["date"].min()), "last_date": str(prices["date"].max()),
        "trading_days": int(prices["date"].nunique()), "price_rows": len(prices),
        "securities": len(securities), "status": securities["status"].value_counts().to_dict(),
        "rows_without_isin": int(prices["isin"].isna().sum()),
        "events_by_kind": events["kind"].value_counts().to_dict(),
        "events_by_method": events["method"].value_counts().to_dict(),
        "unparsed_by_reason": unparsed["reason"].value_counts().to_dict(),
    }

    close = adjusted.pivot_table(index="date", columns="security_id", values="adj_close")
    raw = prices.pivot_table(index="date", columns="security_id", values="close")
    returns = {"adjusted": close.ffill().pct_change(fill_method=None).where(close.notna()),
               "raw": raw.ffill().pct_change(fill_method=None).where(raw.notna())}
    report["index_rebuild"] = {}
    names = {"Nifty 50": "NIFTY", "Nifty 100": "CNX 100", "Nifty 500": "CNX 500"}
    for name in REBUILD:
        w = weights[(weights["index_name"] == names[name])].dropna(subset=["security_id", "weight"])
        off = bench[(bench["index_name"] == name) & (bench["source"] == "proxy_price_plus_yield")]
        off = off.set_index("date")["close"]
        if w.empty:
            continue
        for kind, r in returns.items():
            res, cov = rebuild_index(w, r, off)
            if len(res) > 20:
                stats = rebuild_stats(res)
                stats.update(weight_coverage=round(cov, 4), first=str(res.index[0]), last=str(res.index[-1]))
                report["index_rebuild"][f"{name} ({kind})"] = stats

    adj_ret = returns["adjusted"]
    checks = []
    for e in events[events["kind"].isin(["split", "bonus"])].itertuples():
        s = adj_ret[e.security_id] if e.security_id in adj_ret else None
        if s is None:
            continue
        after = s[s.index >= e.ex_date].dropna()
        if len(after):
            checks.append((e.security_id, e.ex_date, e.purpose, float(after.iloc[0])))
    bad = [x for x in checks if abs(x[3]) > 0.25]
    report["split_bonus_events"] = {"checked": len(checks), "adjusted_move_over_25pct": len(bad),
                                    "examples": [[x[0], str(x[1]), x[2], round(x[3], 3)] for x in bad[:25]]}

    # Jumps between consecutive sessions, restricted to stocks while in the universe.
    cal = list(close.index)
    member_months = members[members["source"] != "official_current_list"]
    universe = set()
    months = sorted(member_months["effective_from"].unique())
    groups = member_months.groupby("effective_from")["security_id"].apply(set).to_dict()
    for i, start in enumerate(months):
        end = months[i + 1] if i + 1 < len(months) else dt.date.max
        universe |= {(d, s) for d in cal if start <= d < end for s in groups[start]}
    # Total return, so that large special dividends count as explained.
    total = adjusted.pivot_table(index="date", columns="security_id", values="tr_close")
    strict = total.ffill().pct_change(fill_method=None).where(total.notna() & total.shift().notna())
    jumps = strict.stack()
    jumps = jumps[jumps.abs() > 0.25]
    in_u = jumps[[k in universe for k in jumps.index]]
    report["unexplained_moves_over_25pct"] = {
        "all_stocks": len(jumps), "while_in_universe": len(in_u),
        "drops_while_in_universe": int((in_u < 0).sum()),
        "worst_in_universe": [[s, str(d), round(float(v), 3)] for (d, s), v in in_u.sort_values().head(25).items()],
    }

    overlap = {}
    proxy = membership.build(prices, official=None)
    by_month = proxy.groupby("as_of")["security_id"].apply(set).to_dict()
    cnx = weights[weights["index_name"] == "CNX 100"].dropna(subset=["security_id"])
    hits = [len(set(g["security_id"]) & by_month[d]) / g["security_id"].nunique()
            for d, g in cnx.groupby("date") if d in by_month]
    if hits:
        overlap["cnx100_members_captured_2010_2013"] = {"months": len(hits), "mean": round(float(np.mean(hits)), 4),
                                                        "min": round(float(np.min(hits)), 4)}
    current = set(members.loc[members["source"] == "official_current_list", "security_id"])
    if current and by_month:
        last = max(by_month)
        overlap["current_nifty200_captured"] = {"as_of": str(last), "official_resolved": len(current),
                                                "in_proxy": len(current & by_month[last])}
    report["membership_proxy"] = overlap
    report["membership_rows_by_source"] = members["source"].value_counts().to_dict()

    cagr = {}
    for (name, source), g in bench[bench["index_name"].isin(FACTSHEET)].groupby(["index_name", "source"]):
        s = g.set_index("date")["tr_close"].sort_index()
        end = s[s.index <= dt.date(2026, 11, 30)]
        start = s[s.index <= dt.date(2021, 11, 30)]
        cagr[f"{name} ({source})"] = {
            "first_date": str(s.index[0]), "points": len(s),
            "cagr_5y_to_2026_11_30": round(float(((end.iloc[-1] / start.iloc[-1]) ** 0.2 - 1) * 100), 2)
            if len(start) and s.index[-1] >= dt.date(2026, 11, 20) else None,
            "factsheet": FACTSHEET[name]}
    report["benchmarks"] = cagr

    (c.BUILT / "validation.json").write_text(json.dumps(report, indent=2, default=str))
    print(json.dumps(report, indent=2, default=str))
