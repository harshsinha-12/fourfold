"""Incremental NSE cache and date-bounded inputs for the paper run."""
import calendar
import datetime as dt
import json
from pathlib import Path
import shutil
import tempfile

import numpy as np
import pandas as pd

from . import benchmarks, build, config as c, download, market, membership, parse
from .ledger import canonical


FUNDS = {"Nifty 200 fund": "Nifty 200", "Momentum 30 fund": "Nifty200 Momentum 30"}


def incremental(as_of, fetcher=None):
    """Refresh recent holes and fetch new session bundles using the original limits."""
    f = fetcher or download.Fetcher()
    cached = sorted(f.root.glob("bhav/*/*.zip"))
    start = parse.file_date(cached[-1]) - dt.timedelta(days=download.MISS_GRACE_DAYS) if cached else c.START
    for name, url in download.REFERENCE.items():
        # Renames must be picked up. Sector and face value files stay as first downloaded, so that
        # a later edit to them cannot change past decisions.
        f.fetch(c.ARCHIVE + url, f"reference/{name}", refresh=name == "symbolchange.csv")
    recent = set(download.days(start, as_of))
    for item in cached:
        day = parse.file_date(item)
        if dt.date(2026, 12, 22) <= day <= as_of and any(
                not (f.root / source(day)[1]).exists() for source in (download.pr_source, download.ind_source)):
            recent.add(day)
    for day in sorted(recent):
        if f.fetch(*download.bhav_source(day), date=day):
            if day >= c.PR_FIRST:
                f.fetch(*download.pr_source(day), date=day)
            if day >= c.IND_FIRST:
                f.fetch(*download.ind_source(day), date=day)
    if f.stats["failed"]:
        raise RuntimeError(f"NSE download had {f.stats['failed']} failures; retry before processing paper sessions")
    print("NSE", f.stats)
    return f.stats


def build_current(folder):
    """Build separately from v1; publish a complete generation with one atomic pointer."""
    paths = [p for base in (c.RAW, c.MANUAL, c.DATA / "manual_price")
             for p in base.rglob("*") if p.is_file() and not p.name.endswith((".404", ".part"))]
    manifest = [[str(p), p.stat().st_mtime_ns, p.stat().st_size] for p in sorted(paths)]
    pointer = folder / "build.json"
    old = json.loads(pointer.read_text()) if pointer.exists() else None
    generation = old["folder"] if old else ""
    local = generation.startswith("built-") and Path(generation).name == generation
    if local and old["inputs"] == manifest and (folder / generation).is_dir():
        return folder / old["folder"]
    stage = Path(tempfile.mkdtemp(prefix="built-", dir=folder))
    try:
        build.run(output=stage)
        temp = pointer.with_suffix(".tmp")
        temp.write_text(canonical({"folder": stage.name, "inputs": manifest}))
        temp.replace(pointer)
    except BaseException:
        shutil.rmtree(stage)
        raise
    if local:
        shutil.rmtree(folder / generation, ignore_errors=True)
    return stage


def month_confirmed(day, through):
    if day.day == calendar.monthrange(day.year, day.month)[1]:
        return True
    month_end = day.replace(day=calendar.monthrange(day.year, day.month)[1])
    return through is not None and day <= month_end < through and (month_end - day).days <= 4


def stable_ids(securities):
    """security_id -> the first symbol the security ever traded under.

    security_id is the latest symbol, so a rename would otherwise rewrite every recorded decision.
    A later, unrelated user of the same first symbol gets its first date appended.
    """
    table = securities.assign(first=securities["symbols"].str.split(",").str[0])
    table = table.sort_values(["first", "first_date", "security_id"])
    later = table["first"].duplicated()
    keys = table["first"].where(~later, table["first"] + "@" + table["first_date"].astype(str))
    return dict(zip(table["security_id"], keys))


def sectors(reference, isins):
    """Industry per security, matched on the ISIN's issuer prefix.

    A split gives a share a new ISIN. Matching the whole number would make a past decision's
    sector depend on whether data after the split had been read yet.
    """
    known = reference.dropna(subset=["Industry"])
    labels = dict(zip(known["ISIN Code"].str[:7], known["Industry"]))
    return [next((labels[i[:7]] for i in own if i[:7] in labels), None) for own in isins]


def load(built, start, end, require_bundles=False, confirm_through=None, recorded_months=()):
    since = start - dt.timedelta(days=560)
    where = [("date", ">=", since), ("date", "<=", end)]
    cols = ["date", "security_id", "open", "high", "low", "close", "value", "isin"]
    raw = pd.read_parquet(built / "prices.parquet", columns=cols, filters=where)
    dates = sorted(raw["date"].unique())
    if not dates:
        raise ValueError(f"No price sessions through {end}")
    if require_bundles:
        # An incomplete archive session must never be sealed as processed.
        stop = next((d for d in dates if d >= start
                     and any(not (c.RAW / source(d)[1]).exists()
                             for source in (download.pr_source, download.ind_source))), None)
        if stop is not None:
            print(f"Waiting for NSE corporate-action and index files for {stop}")
            confirm_through = None
            dates = [d for d in dates if d < stop]
            raw = raw[raw["date"] < stop]
    last = dates[-1]
    keys = stable_ids(pd.read_parquet(built / "securities.parquet"))
    raw["security_id"] = raw["security_id"].map(keys)
    members = pd.read_parquet(built / "membership.parquet")
    members["security_id"] = members["security_id"].map(keys)
    members = members[(members["source"] != "official_current_list") & members["as_of"].isin(dates)]
    if not (month_confirmed(last, confirm_through) or last in recorded_months):
        members = members[members["as_of"] != last]
    elif last not in set(members["as_of"]):
        # The legacy build omits the open calendar month. Compute exactly its last available list.
        tail_start = dates[max(0, len(dates) - membership.LOOKBACK)]
        tail = membership.build(raw[raw["date"] >= tail_start], include_latest=True)
        members = pd.concat([members, tail[tail["as_of"] == last]], ignore_index=True)
    ids = sorted(members["security_id"].unique())
    mapping = {name: j for j, name in enumerate(ids)}
    raw = raw[raw["security_id"].isin(mapping)]
    adjusted = pd.read_parquet(built / "adjusted.parquet", columns=["date", "security_id", "adj_close", "tr_close"],
                               filters=[("date", ">=", since), ("date", "<=", last)])
    adjusted["security_id"] = adjusted["security_id"].map(keys)
    adjusted = adjusted[adjusted["security_id"].isin(mapping)]
    events = pd.read_parquet(built / "corporate_actions.parquet")
    events["security_id"] = events["security_id"].map(keys)
    events = events[events["security_id"].isin(mapping) & events["ex_date"].between(dates[0], last)]

    def wide(frame, col, ffill=False):
        rows = frame.pivot(index="date", columns="security_id", values=col).reindex(index=dates, columns=ids)
        return (rows.ffill() if ffill else rows).to_numpy(float)

    pos = {d: i for i, d in enumerate(dates)}
    ref = pd.read_csv(c.RAW / "reference" / "ind_nifty500list.csv")
    isin = raw.dropna(subset=["isin"]).sort_values("date").groupby("security_id")["isin"].unique()
    sector = sectors(ref, [isin.get(s, []) for s in ids])
    bench = pd.read_parquet(built / "benchmarks.parquet")
    bench = bench[bench["date"] <= last]
    index = price_index(dates)
    close = wide(raw, "close")
    m = market.Market(dates, ids, wide(raw, "open"), wide(raw, "high"), wide(raw, "low"), close,
                      wide(raw, "value"), wide(adjusted, "adj_close", True), wide(adjusted, "tr_close", True),
                      market.make_events(dates, close, [(mapping[e.security_id], e.ex_date, e.price_factor,
                                                        e.div_factor) for e in events.itertuples()]),
                      [(pos[d], set(group["security_id"].map(mapping))) for d, group in members.groupby("as_of")],
                      index, sector, forward=True)
    # Records use the permanent id; the dashboard shows the symbol a stock trades under now.
    m.names = {key: symbol for symbol, key in keys.items()}
    return m, bench


def price_index(dates):
    files = c.DATA / "manual_price" / "NIFTY 200"
    manual = market.index_prices() if any(files.glob("*.csv")) else pd.Series(dtype=float)
    closes = manual.to_dict()
    manual_end = manual.index.max() if len(manual) else dt.date.min
    for day in dates:
        if day <= manual_end:
            continue
        path = c.RAW / download.ind_source(day)[1]
        if path.exists():
            frame = parse.read_ind_close(path, day)
            values = frame.loc[frame["index_name"].map(benchmarks.canonical) == "Nifty 200", "close"].dropna()
            if len(values):
                closes[day] = float(values.iloc[0])
    return np.array([closes.get(day, np.nan) for day in dates], dtype=float)


def total_return(bench, index, dates, manual):
    """Use official points and chain daily price/yield across missing official sessions."""
    proxy = bench[(bench["source"] == "proxy_price_plus_yield") & (bench["index_name"] == index)]
    proxy = proxy.set_index("date").sort_index()
    price = proxy["close"]
    yield_ = proxy["div_yield"].ffill().fillna(0) / 100
    calendar_days = pd.Series(pd.to_datetime(price.index), index=price.index).diff().dt.days
    growth = price / price.shift() + yield_ * calendar_days / 365
    official = manual[manual["index_name"] == index].set_index("date")["tr_close"]
    # Evaluate every date chronologically. A later official point cannot backfill an earlier one.
    level, previous_official = None, None
    rows = {}
    for d in sorted(set(dates) | set(official.index[official.index <= dates[-1]]) | set(price.index[price.index <= dates[-1]])):
        if d in official and np.isfinite(official[d]) and official[d] > 0:
            level, previous_official = float(official[d]), d
            rows[d] = (level, "official")
        elif d in growth and np.isfinite(growth[d]) and growth[d] > 0 and level is not None:
            level *= growth[d]
            rows[d] = (level, "price + yield proxy")
        elif d in price and level is None and np.isfinite(price[d]) and price[d] > 0:
            level = float(price[d])
            rows[d] = (level, "price + yield proxy")
    return rows, previous_official
