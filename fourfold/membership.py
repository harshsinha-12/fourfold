"""Point-in-time Nifty 200 membership.

NSE's archive has no historical Nifty 200 list. Each row therefore carries its source:
  official_ffix_cnx100   the stock was in the official CNX 100 (a subset of CNX 200), 2010 to mid 2013
  proxy_traded_value     filled from the most traded stocks as of that date
  official_current_list  the list NSE publishes today, valid only for its download date
"""
import pandas as pd

SIZE = 200
LOOKBACK = 126          # trading days, about six months
MIN_PRESENCE = 0.8      # share of the lookback a stock must have traded


def monthly_dates(calendar: list) -> list:
    """Last trading day of each complete month."""
    return [d for d, nxt in zip(calendar, calendar[1:]) if (d.year, d.month) != (nxt.year, nxt.month)]


def build(prices: pd.DataFrame, official: dict | None = None, size=SIZE, lookback=LOOKBACK, include_latest=False) -> pd.DataFrame:
    """prices: security_id, date, value. official: {as_of_date: set(security_id)} partial members.

    Uses only data up to and including as_of. The list applies from the next trading day.
    """
    official = official or {}
    value = prices.pivot_table(index="date", columns="security_id", values="value", aggfunc="sum")
    calendar = list(value.index)
    pos = {d: i for i, d in enumerate(calendar)}
    rows = []
    ends = monthly_dates(calendar)
    if include_latest and calendar:
        ends.append(calendar[-1])
    for as_of in ends:
        i = pos[as_of]
        if i + 1 < lookback:
            continue
        win = value.iloc[i + 1 - lookback: i + 1]
        ok = (win.notna().mean() >= MIN_PRESENCE) & value.iloc[i - 4: i + 1].notna().any()
        median = win.loc[:, ok].median().sort_values(ascending=False)
        known = sorted(official.get(as_of, set()) & set(value.columns))
        chosen = [(s, "official_ffix_cnx100") for s in known]
        fill = [s for s in median.index if s not in set(known)][: max(size - len(known), 0)]
        chosen += [(s, "proxy_traded_value") for s in fill]
        rank = {s: n + 1 for n, s in enumerate(median.index)}
        rows += [(as_of, (calendar[i + 1] if i + 1 < len(calendar) else None), s, rank.get(s), src) for s, src in chosen]
    return pd.DataFrame(rows, columns=["as_of", "effective_from", "security_id", "traded_value_rank", "source"])
