"""Turn data/raw into data/built/*.parquet and a DuckDB file of views. Deterministic and offline."""
import datetime as dt

import duckdb
import pandas as pd

from . import actions, adjust, benchmarks, config as c, identity, membership, parse


def load_prices():
    files = sorted((c.RAW / "bhav").glob("*/*.zip"))
    frames = [parse.read_bhav(p, parse.file_date(p)) for p in files]
    print(f"bhavcopy days: {len(files)}")
    return pd.concat(frames, ignore_index=True)


def load_pr():
    acts, idx, weights = [], [], []
    for p in sorted((c.RAW / "pr").glob("*/*.zip")):
        out = parse.read_pr(p, parse.file_date(p))
        acts += out["actions"]
        idx += out["index"]
        weights += out["weights"]
    return (pd.DataFrame(acts, columns=["seen", "symbol", "ex_date", "record_date", "purpose"]),
            pd.DataFrame(idx, columns=["date", "index_name", "close"]),
            pd.DataFrame(weights, columns=["date", "index_name", "symbol", "issue_cap", "investible_factor",
                                           "weight"]))


def is_fund(prices):
    """ETFs and fund units trade in EQ series but are not stocks."""
    isin = prices.groupby("security_id")["isin"].last()
    funds = set(isin[isin.str.startswith("INF", na=False)].index)
    pattern = r"BEES$|ETF|LIQUID(?:CASE)?$|^GOLDSHARE$"
    no_isin = isin[isin.isna()].index
    return funds | set(no_isin[no_isin.str.contains(pattern, regex=True)])


def dedupe_actions(raw):
    """Bc files repeat each event daily. Keep one per (symbol, ex_date, purpose).

    If an event was rescheduled (later or earlier), drop the stale ex-date: it stopped being
    listed before that date arrived, and the same purpose then appeared under another date.
    """
    if raw.empty:
        return raw.assign(last_seen=[])
    g = raw.groupby(["symbol", "ex_date", "purpose"], as_index=False).agg(
        first_seen=("seen", "min"), last_seen=("seen", "max"))
    stale = []
    for _, grp in g.groupby(["symbol", "purpose"]):
        rows = list(grp.itertuples())
        for a in rows:
            if a.last_seen < a.ex_date and any(
                    b.first_seen > a.last_seen and abs((b.ex_date - a.ex_date).days) <= 60 for b in rows):
                stale.append(a.Index)
    return g.drop(index=stale)


def build_events(acts, prices, changes, face_value):
    """One row per (security, ex_date, kind) with its price and dividend factors."""
    by_sym = {}
    for sym, d, sid in prices[["symbol", "date", "security_id"]].itertuples(index=False):
        by_sym.setdefault(sym, []).append((d, sid))
    for v in by_sym.values():
        v.sort()
    series = {sid: (g["date"].to_numpy(), g["open"].to_numpy(), g["close"].to_numpy())
              for sid, g in prices.groupby("security_id")}

    def lookup(symbol, ex):
        rows = by_sym.get(symbol) or by_sym.get(identity.terminal_symbol(symbol, ex, changes))
        if not rows:
            return None
        # The security using this symbol on the trading day nearest the ex-date.
        return min(rows, key=lambda r: abs((r[0] - ex).days))[1]

    parsed, unparsed, no_ratio = {}, [], {}
    for row in acts.itertuples():
        comps = actions.parse_purpose(row.purpose)
        sid = lookup(row.symbol, row.ex_date)
        if sid is None:
            unparsed.append((row.symbol, row.ex_date, row.purpose, "symbol_not_in_bhavcopy"))
            continue
        for x in comps:
            if x["kind"].endswith("_unparsed"):
                no_ratio[(sid, row.ex_date, x["kind"].removesuffix("_unparsed"))] = (row.symbol, row.purpose)
                continue
            key = (sid, row.ex_date, x["kind"])
            old = parsed.get(key)
            # Separate announcements on one day (interim + special) add up; restatements do not.
            if old and x["kind"] == "dividend":
                if x["amount"] is not None and old["amount"] is not None and old["last_seen"] == row.last_seen:
                    old.setdefault("amounts", {old["amount"]}).add(x["amount"])
                    continue
            if not old or row.last_seen >= old["last_seen"]:
                parsed[key] = dict(x, purpose=row.purpose, last_seen=row.last_seen, symbol=row.symbol)

    events = []
    for (sid, ex, kind), x in sorted(parsed.items()):
        dates, opens, closes = series[sid]
        i = dates.searchsorted(ex)
        if i == 0 or i >= len(dates):
            continue  # nothing before or after the ex-date: no price to adjust
        method = "announced"
        if kind in ("split", "bonus"):
            factor = (actions.split_factor(x["old_fv"], x["new_fv"]) if kind == "split"
                      else actions.bonus_factor(x["a"], x["b"]))
            # A split and a bonus on one day open at the product of the two.
            for other in ("split", "bonus"):
                o = parsed.get((sid, ex, other))
                if other != kind and o:
                    factor *= (actions.split_factor(o["old_fv"], o["new_fv"]) if other == "split"
                               else actions.bonus_factor(o["a"], o["b"]))
            j = actions.confirm_ex_index(factor, opens, closes, i)
            if j is None:
                unparsed.append((x["symbol"], ex, x["purpose"], "no_price_gap_to_confirm"))
                continue
            if j != i:
                i, ex, method = j, dates[j], "ex_date_corrected_from_price"
        prev, ex_open, ex_close = closes[i - 1], opens[i], closes[i]
        pf = df = 1.0
        fv = face_value.get(sid)
        if kind == "bonus":
            pf = actions.bonus_factor(x["a"], x["b"])
        elif kind == "split":
            pf = actions.split_factor(x["old_fv"], x["new_fv"])
        elif kind == "rights":
            if x["premium"] is None:
                method = "rights_without_price"
            else:
                pf = actions.rights_factor(x["a"], x["b"], x["premium"] + (fv or 0), prev)
                method = "terp" if fv else "terp_without_face_value"
        elif kind == "dividend":
            amount = sum(x["amounts"]) if "amounts" in x else x["amount"]
            if amount is None and x["pct"] and fv:
                amount = x["pct"] / 100 * fv
            if amount is None:
                method = "dividend_without_amount"
            else:
                df = actions.dividend_factor(amount, prev)
        else:
            known = 1.0
            for other in ("split", "bonus"):
                if o := parsed.get((sid, dates[i], other)):
                    known *= (actions.split_factor(o["old_fv"], o["new_fv"]) if other == "split"
                              else actions.bonus_factor(o["a"], o["b"]))
            pf, method = actions.market_factor(prev, ex_open, ex_close, 0.03 if kind == "demerger" else 0.20, known)
        events.append((sid, ex, kind, x["symbol"], pf, df, method, x["purpose"]))
    # NSE truncates or abbreviates some notices. Take the ratio from the price gap, if it shows one.
    for (sid, ex, kind), (symbol, purpose) in sorted(no_ratio.items()):
        if (sid, ex, kind) in parsed:
            continue  # another wording of the same notice gave the ratio
        dates, opens, closes = series[sid]
        i = dates.searchsorted(ex)
        for j in (i, i + 1, i - 1, i + 2, i - 2):
            if 0 < j < len(dates):
                ratio = actions.infer_ratio(closes[j - 1], closes[j], opens[j])
                if ratio:
                    events.append((sid, dates[j], kind, symbol, ratio, 1.0, "ratio_from_price", purpose))
                    break
        else:
            unparsed.append((symbol, ex, purpose, f"{kind}_without_ratio"))
    cols = ["security_id", "ex_date", "kind", "symbol", "price_factor", "div_factor", "method", "purpose"]
    frame = pd.DataFrame(events, columns=cols)
    # Two announcements can be corrected onto the same session.
    one_off = frame["kind"] != "dividend"
    frame = frame[~(one_off & frame.duplicated(["security_id", "ex_date", "kind"]))].reset_index(drop=True)
    return (frame,
            pd.DataFrame(unparsed, columns=["symbol", "ex_date", "purpose", "reason"]).drop_duplicates())


def inferred_events(prices, events):
    """Where no announcement exists, recognise splits and bonuses from the price gap.

    Applied only when (a) the date precedes the PR archive (2009), or (b) the ISIN changed on
    the same day, which is what a face value split does.
    """
    known = {}
    for sid, ex in events.loc[events["price_factor"] != 1, ["security_id", "ex_date"]].itertuples(index=False):
        known.setdefault(sid, []).append(ex)
    p = prices[["security_id", "date", "open", "close", "isin"]].copy()
    g = p.groupby("security_id")
    p["prev"] = g["close"].shift()
    p["prev_isin"] = g["isin"].shift()
    p["prev_date"] = g["date"].shift()
    p = p[p["close"] / p["prev"] <= 0.72]
    out = []
    for r in p.itertuples():
        isin_changed = isinstance(r.isin, str) and isinstance(r.prev_isin, str) and r.isin != r.prev_isin
        if not (r.date < c.PR_FIRST or isin_changed) or (r.date - r.prev_date).days > 15:
            continue
        if any(abs((r.date - ex).days) <= 7 for ex in known.get(r.security_id, [])):
            continue
        ratio = actions.infer_ratio(r.prev, r.close, r.open)
        if ratio:
            method = "inferred_isin_change" if isin_changed else "inferred_price_gap"
            out.append((r.security_id, r.date, "inferred", r.security_id, ratio, 1.0, method, None))
    return pd.DataFrame(out, columns=events.columns)


def run(output=None):
    built = output or c.BUILT
    built.mkdir(parents=True, exist_ok=True)
    ref = c.RAW / "reference"
    prices = load_prices()
    changes = identity.build_changes(parse.read_symbol_changes(ref / "symbolchange.csv"))
    prices["security_id"] = identity.assign_ids(prices, changes)
    funds = is_fund(prices)
    prices = prices[~prices["security_id"].isin(funds)]
    # Two symbols can resolve to one id on the same day during a rename; keep the more traded.
    prices = (prices.sort_values("value", ascending=False).drop_duplicates(["security_id", "date"])
              .sort_values(["security_id", "date"]).reset_index(drop=True))
    print(f"price rows: {len(prices):,}, securities: {prices['security_id'].nunique():,}, funds dropped: {len(funds)}")

    acts_raw, pd_index, weights = load_pr()
    listed = pd.read_csv(ref / "EQUITY_L.csv", skipinitialspace=True)
    listed.columns = [x.strip() for x in listed.columns]
    by_isin = prices.dropna(subset=["isin"]).drop_duplicates("isin", keep="last").set_index("isin")["security_id"]
    face_value = {by_isin[i]: float(v) for i, v in zip(listed["ISIN NUMBER"], listed["FACE VALUE"]) if i in by_isin}

    events, unparsed = build_events(dedupe_actions(acts_raw), prices, changes, face_value)
    inferred = inferred_events(prices, events)
    events = pd.concat([events, inferred], ignore_index=True)
    print(f"events: {len(events):,}, inferred: {len(inferred)}, unparsed: {len(unparsed)}")
    adjusted = adjust.adjust(prices, events)

    last_day = prices["date"].max()
    g = prices.groupby("security_id")
    securities = pd.DataFrame({
        "first_date": g["date"].min(), "last_date": g["date"].max(),
        "symbols": g["symbol"].unique().map(lambda x: ",".join(x)),
        "isins": g["isin"].unique().map(lambda x: ",".join(v for v in x if isinstance(v, str))),
        "last_series": g["series"].last(),
    }).reset_index()
    delisted = parse.read_delisted(ref / "delisted.xlsx")
    delisted_on = {}
    for r in delisted.itertuples():
        delisted_on[r.symbol] = r.delisted_date
    securities["delisted_date"] = securities["security_id"].map(delisted_on)
    # A symbol reused after the delisting date is a different company.
    securities.loc[securities["last_date"] > securities["delisted_date"].fillna(dt.date.max), "delisted_date"] = None

    def status(r):
        if (last_day - r.last_date).days <= 10:
            return "trading"
        return "delisted" if pd.notna(r.delisted_date) else "stopped_trading"
    securities["status"] = [status(r) for r in securities.itertuples()]

    # Point lookups for symbol-keyed sources (ffix files).
    key = {(d, s): sid for d, s, sid in prices[["date", "symbol", "security_id"]].itertuples(index=False)}
    weights["security_id"] = [key.get((d, s)) for d, s in zip(weights["date"], weights["symbol"])]
    for col in ("issue_cap", "investible_factor", "weight"):
        weights[col] = pd.to_numeric(weights[col], errors="coerce")

    month_ends = set(membership.monthly_dates(sorted(prices["date"].unique())))
    cnx100 = weights[(weights["index_name"] == "CNX 100") & weights["date"].isin(month_ends)]
    official = {d: set(g["security_id"].dropna()) for d, g in cnx100.groupby("date")}
    members = membership.build(prices, official, include_latest=output is not None)
    today = pd.read_csv(ref / "ind_nifty200list.csv")
    as_of = dt.date.fromtimestamp((ref / "ind_nifty200list.csv").stat().st_mtime)
    current = [by_isin.get(i) for i in today["ISIN Code"]]
    members = pd.concat([members, pd.DataFrame({
        "as_of": as_of, "effective_from": as_of, "security_id": [x for x in current if x],
        "traded_value_rank": None, "source": "official_current_list"})], ignore_index=True)

    bench = build_benchmarks(pd_index)

    tables = {"prices": prices, "corporate_actions": events, "unparsed_actions": unparsed, "adjusted": adjusted,
              "securities": securities, "membership": members, "index_weights": weights,
              "symbol_changes": pd.DataFrame([(o, n, d) for o, v in changes.items() for d, n in v],
                                             columns=["old_symbol", "new_symbol", "effective_date"]),
              "benchmarks": bench}
    for name, df in tables.items():
        df.to_parquet(built / f"{name}.parquet", index=False)
        print(f"  {name}: {len(df):,} rows")
    if output is not None:
        return
    con = duckdb.connect(str(c.DATA / "fourfold.duckdb"))
    for name in tables:
        con.execute(f"CREATE OR REPLACE VIEW {name} AS SELECT * FROM read_parquet('{c.BUILT / name}.parquet')")
    con.close()


def build_benchmarks(pd_index):
    frames = [parse.read_ind_close(p, parse.file_date(p)) for p in sorted((c.RAW / "ind").glob("*/*.csv"))]
    ind = pd.concat(frames) if frames else pd.DataFrame(columns=["date", "index_name", "close", "div_yield"])
    early = pd_index.assign(div_yield=None, close=pd.to_numeric(pd_index["close"], errors="coerce"))
    both = pd.concat([ind, early])  # ind_close_all first, so it wins on overlapping days
    both["index_name"] = both["index_name"].map(benchmarks.canonical)
    both = both.dropna(subset=["index_name", "close"]).drop_duplicates(["date", "index_name"])
    out = []
    for name, g in both.sort_values("date").groupby("index_name"):
        g = g.copy()
        g["div_yield"] = g["div_yield"].astype(float)
        g["yield_backfilled"] = g["div_yield"].isna()
        g["tr_close"] = benchmarks.tr_proxy(g["date"], g["close"].to_numpy(), g["div_yield"].to_numpy())
        out.append(g.assign(source="proxy_price_plus_yield"))
    proxy = pd.concat(out, ignore_index=True)
    manual = benchmarks.read_manual(c.MANUAL)
    return pd.concat([proxy, manual], ignore_index=True) if len(manual) else proxy
