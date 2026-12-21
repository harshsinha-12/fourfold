"""Built data as date x security arrays, plus the point-in-time ranking."""
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import benchmarks, config as c

MIN_VALUE = 10e7       # Rs 10 crore median daily traded value
MIN_HISTORY = 273      # about 13 months of sessions
VALUE_WINDOW = 126
YEAR = 252


@dataclass
class Params:
    """One version of the rules. The defaults are the frozen main version."""
    ranking: str = "momentum"      # or "high52", "lowvol"
    long1: int = 252
    long2: int = 126
    skip: int = 21
    sma: int = 200
    buy_rank: int = 15
    sell_rank: int = 30
    market_filter: bool = True
    trim: bool = True
    weekly: bool = False


@dataclass
class Ranking:
    order: list              # security columns, best first
    rank: dict
    score: dict
    vol: dict
    above_sma: dict


@dataclass
class Market:
    dates: list
    ids: list
    open: np.ndarray
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray        # raw, NaN when the stock did not trade
    value: np.ndarray
    adj: np.ndarray          # split adjusted close, carried forward
    total: np.ndarray        # total return close, carried forward
    events: dict             # t -> {j: (price_factor, dividend per old share, previous close)}
    members: list            # (t of as_of, set of columns), oldest first
    index_price: np.ndarray  # Nifty 200 price index
    sector: list
    _cache: dict = field(default_factory=dict)
    forward: bool = False

    def __post_init__(self):
        self.pos = {d: i for i, d in enumerate(self.dates)}
        self.last = pd.DataFrame(self.close).ffill().to_numpy()
        self.history = np.cumsum(~np.isnan(self.close), axis=0)

    def universe(self, t: int) -> set:
        found = set()
        for as_of, members in self.members:
            if as_of > t:
                break
            found = members
        return found

    def index_above(self, t: int, sma: int) -> bool:
        window = self.index_price[t + 1 - sma: t + 1]
        return t + 1 >= sma and self.index_price[t] >= window.mean()

    def rank(self, t: int, p: Params) -> Ranking:
        """Uses rows 0..t only."""
        key = (t, p.ranking, p.long1, p.long2, p.skip, p.sma)
        if key in self._cache:
            return self._cache[key]
        need = max(MIN_HISTORY, p.long1 + 1, p.sma)
        cols = []
        if t + 1 >= need:
            for j in sorted(self.universe(t)):
                traded = self.value[t + 1 - VALUE_WINDOW: t + 1, j]
                if (self.history[t, j] >= need and not np.isnan(self.close[t - 4: t + 1, j]).all()
                        and np.nanmedian(traded) >= MIN_VALUE and np.isfinite(self.total[t - p.long1, j])):
                    cols.append(j)
        result = Ranking([], {}, {}, {}, {})
        if cols:
            tr = self.total[:t + 1, cols]
            window = tr[t - YEAR: t + 1]
            vol = (window[1:] / window[:-1] - 1).std(axis=0, ddof=1) * np.sqrt(YEAR)
            vol = np.maximum(vol, 0.01)
            adj = self.adj[:, cols]
            if p.ranking == "momentum":
                parts = [(tr[t - p.skip] / tr[t - long] - 1) / vol for long in (p.long1, p.long2)]
                if self.forward:
                    # Canonicalize ratios before standardizing. Later back-adjustments
                    # rescale old prices and can otherwise break exact ties.
                    parts = [np.round(x, 12) for x in parts]
                    score = sum((x - x.mean()) / x.std() if x.std() else np.zeros_like(x)
                                for x in parts) / 2
                else:
                    score = sum((x - x.mean()) / x.std() for x in parts) / 2
            elif p.ranking == "high52":
                score = adj[t] / np.nanmax(adj[t + 1 - YEAR: t + 1], axis=0)
            else:
                score = -vol
            average = np.nanmean(adj[t + 1 - p.sma: t + 1], axis=0)
            above = adj[t] >= average
            if self.forward:
                above = np.round(adj[t] / average, 12) >= 1
                vol = np.round(vol, 12)
            best = sorted(range(len(cols)), key=lambda i: (-score[i], cols[i]))
            result = Ranking(
                order=[cols[i] for i in best],
                rank={cols[i]: n + 1 for n, i in enumerate(best)},
                score={cols[i]: float(score[i]) for i in best},
                vol={cols[i]: float(vol[i]) for i in best},
                above_sma={cols[i]: bool(above[i]) for i in best})
        self._cache[key] = result
        return result


def make_events(dates, close, rows):
    """rows: (column, ex_date, price_factor, div_factor). Each applies on the first session
    on or after its ex-date on which the stock trades."""
    calendar = np.array(dates)
    merged: dict = {}
    for j, ex, pf, df in rows:
        t = int(np.searchsorted(calendar, ex))
        while t < len(dates) and np.isnan(close[t, j]):
            t += 1
        if t == 0 or t >= len(dates):
            continue
        old = merged.get((t, j), (1.0, 1.0))
        merged[(t, j)] = (old[0] * pf, old[1] * df)
    events: dict = {}
    for (t, j), (pf, df) in merged.items():
        before = close[:t, j]
        before = before[~np.isnan(before)]
        if len(before):
            events.setdefault(t, {})[j] = (pf, (1 - df) * float(before[-1]), float(before[-1]))
    return events


def index_prices() -> pd.Series:
    """Official Nifty 200 price index from the hand-downloaded files (needed for the market filter)."""
    files = sorted((c.DATA / "manual_price" / "NIFTY 200").glob("*.csv"))
    if not files:
        raise SystemExit("data/manual_price/NIFTY 200/ is empty: the market filter needs the price index")
    df = pd.concat(pd.read_csv(f, thousands=",") for f in files)
    s = pd.Series(df["Close"].astype(float).to_numpy(), index=pd.to_datetime(df["Date"], dayfirst=True).dt.date)
    return s[~s.index.duplicated()].sort_index()


def official_total_return(name: str) -> pd.Series:
    m = benchmarks.read_manual(c.MANUAL)
    return m[m["index_name"] == name].set_index("date")["tr_close"].sort_index()


def load() -> Market:
    members = pd.read_parquet(c.BUILT / "membership.parquet")
    members = members[members["source"] != "official_current_list"]
    ids = sorted(members["security_id"].unique())
    column = {s: j for j, s in enumerate(ids)}

    prices = pd.read_parquet(c.BUILT / "prices.parquet")
    dates = sorted(prices["date"].unique())
    prices = prices[prices["security_id"].isin(column)]
    adjusted = pd.read_parquet(c.BUILT / "adjusted.parquet")
    adjusted = adjusted[adjusted["security_id"].isin(column)]

    def wide(df, col):
        return df.pivot(index="date", columns="security_id", values=col).reindex(index=dates, columns=ids)

    close = wide(prices, "close").to_numpy(float)
    events = pd.read_parquet(c.BUILT / "corporate_actions.parquet")
    events = events[events["security_id"].isin(column)]
    rows = [(column[e.security_id], e.ex_date, e.price_factor, e.div_factor) for e in events.itertuples()]

    position = {d: i for i, d in enumerate(dates)}
    by_month = [(position[d], {column[s] for s in g["security_id"]}) for d, g in members.groupby("as_of")]

    reference = c.RAW / "reference"
    labels = pd.read_csv(reference / "ind_nifty500list.csv")
    industry = dict(zip(labels["ISIN Code"], labels["Industry"]))
    isin = prices.dropna(subset=["isin"]).groupby("security_id")["isin"].unique()
    sector = [next((industry[i] for i in isin.get(s, []) if i in industry), None) for s in ids]

    index = index_prices().reindex(dates, method="ffill").to_numpy(float)
    return Market(dates=dates, ids=ids, open=wide(prices, "open").to_numpy(float),
                  high=wide(prices, "high").to_numpy(float), low=wide(prices, "low").to_numpy(float),
                  close=close, value=wide(prices, "value").to_numpy(float),
                  adj=wide(adjusted, "adj_close").ffill().to_numpy(float),
                  total=wide(adjusted, "tr_close").ffill().to_numpy(float),
                  events=make_events(dates, close, rows), members=sorted(by_month), index_price=index,
                  sector=sector)
