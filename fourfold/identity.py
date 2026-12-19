"""Give every traded company one stable security_id across renames and ISIN changes.

1. Follow symbolchange.csv forward in time, so old rows carry the latest symbol.
   A symbol reused after its change date belongs to someone else and is left alone.
2. Split a symbol that was reused after a long gap by an unrelated issuer.
3. Merge groups that share an ISIN issuer+type code and never trade on the same day
   (renames that symbolchange.csv does not list).
"""
import datetime as dt

import pandas as pd

REUSE_GAP_DAYS = 365


def terminal_symbol(symbol, date, changes):
    """changes: {old_symbol: [(effective_date, new_symbol), ...] sorted by date}."""
    seen = set()
    while True:
        nxt = next(((d, n) for d, n in changes.get(symbol, []) if d > date and (symbol, d) not in seen), None)
        if nxt is None:
            return symbol
        seen.add((symbol, nxt[0]))
        date, symbol = nxt


def build_changes(rows):
    """rows: iterable of (old_symbol, new_symbol, effective_date)."""
    out = {}
    for old, new, eff in rows:
        if old != new:
            out.setdefault(old, []).append((eff, new))
    for v in out.values():
        v.sort()
    return out


def _issuer(isin):
    return isin[:7] if isinstance(isin, str) and len(isin) == 12 else None


def assign_ids(df: pd.DataFrame, changes: dict) -> pd.Series:
    """df has columns date (datetime.date), symbol, isin. Returns security_id per row."""
    pairs = df[["symbol", "date"]]
    # Resolve once per (symbol, era) instead of once per row.
    term = {}
    keys = []
    for s, d in zip(pairs["symbol"].to_numpy(), pairs["date"].to_numpy()):
        era = sum(1 for eff, _ in changes.get(s, []) if eff <= d)
        k = (s, era)
        if k not in term:
            term[k] = terminal_symbol(s, d, changes)
        keys.append(term[k])
    work = pd.DataFrame({"term": keys, "date": df["date"].to_numpy(), "isin": df["isin"].to_numpy()},
                        index=df.index)

    # Step 2: split reused symbols.
    ids = {}
    for sym, g in work.sort_values("date").groupby("term", sort=False):
        dates = g["date"].to_numpy()
        isins = g["isin"].to_numpy()
        segment, last_issuer = 0, None
        labels = []
        for i in range(len(g)):
            issuer = _issuer(isins[i])
            if i and (dates[i] - dates[i - 1]).days > REUSE_GAP_DAYS and issuer and last_issuer \
                    and issuer != last_issuer:
                segment += 1
            last_issuer = issuer or last_issuer
            labels.append(sym if not segment else f"{sym}~{segment}")
        ids.update(zip(g.index, labels))
    sid = pd.Series(ids).reindex(df.index)

    # Step 3: merge by ISIN issuer+security type when date ranges do not overlap.
    meta = pd.DataFrame({"sid": sid, "key": df["isin"].str[:9], "date": df["date"]})
    meta = meta[meta["key"].str.startswith("INE", na=False)]
    spans = meta.groupby(["key", "sid"])["date"].agg(["min", "max"]).reset_index()
    rename = {}
    for _, g in spans.groupby("key"):
        if len(g) < 2:
            continue
        g = g.sort_values("max", ascending=False)
        keep = g.iloc[0]
        lo = keep["min"]
        for row in g.iloc[1:].itertuples():
            if row.max < lo:
                rename[row.sid] = keep["sid"]
                lo = row.min
    def resolve(x):
        while x in rename:
            x = rename[x]
        return x
    return sid.map(resolve)
