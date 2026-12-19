"""Back-adjust prices. Raw prices are never changed; adjusted series are separate columns."""
import numpy as np
import pandas as pd


def cumulative_factor(dates: np.ndarray, ex_dates: np.ndarray, factors: np.ndarray) -> np.ndarray:
    """For each date, the product of factors whose ex-date is strictly later.

    dates must be sorted. An ex-date on a day the stock did not trade takes effect
    on its next trading day, which the strict comparison handles naturally.
    """
    out = np.ones(len(dates))
    for ex, f in zip(ex_dates, factors):
        out[: np.searchsorted(dates, ex, side="left")] *= f
    return out


def adjust(prices: pd.DataFrame, events: pd.DataFrame) -> pd.DataFrame:
    """prices: security_id, date, open, high, low, close, volume (sorted by id, date).
    events: security_id, ex_date, price_factor, div_factor.

    adj_* reflect splits, bonuses, rights and demergers. tr_close also reinvests dividends.
    """
    pf = np.ones(len(prices))
    tf = np.ones(len(prices))
    by_id = {k: g for k, g in events.groupby("security_id")}
    positions = prices.groupby("security_id", sort=False).indices
    dates = prices["date"].to_numpy()
    for sid, idx in positions.items():
        ev = by_id.get(sid)
        if ev is None:
            continue
        d = dates[idx]
        ex = ev["ex_date"].to_numpy()
        pf[idx] = cumulative_factor(d, ex, ev["price_factor"].to_numpy())
        tf[idx] = pf[idx] * cumulative_factor(d, ex, ev["div_factor"].to_numpy())
    out = prices[["security_id", "date"]].copy()
    for col in ("open", "high", "low", "close"):
        out[f"adj_{col}"] = prices[col].to_numpy() * pf
    out["adj_volume"] = prices["volume"].to_numpy() / pf
    out["tr_close"] = prices["close"].to_numpy() * tf
    out["price_factor"] = pf
    return out
