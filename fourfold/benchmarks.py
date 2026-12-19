"""Benchmark series.

Official total return history is only on niftyindices.com, whose terms forbid automated
collection. So: (a) import CSVs a human downloads into data/manual/, and (b) build a clearly
labelled proxy from the archive's price index plus its published dividend yield.
"""
from pathlib import Path

import pandas as pd

WANTED = {
    "Nifty 200": ("NIFTY 200", "CNX 200"),
    "Nifty200 Momentum 30": ("NIFTY200 MOMENTUM 30",),
    "Nifty 50": ("NIFTY 50", "CNX NIFTY", "S&P CNX NIFTY"),
    "Nifty 100": ("NIFTY 100", "CNX 100"),
    "Nifty 500": ("NIFTY 500", "CNX 500", "S&P CNX 500"),
}
ALIASES = {alias: name for name, aliases in WANTED.items() for alias in aliases}


def canonical(name: str):
    return ALIASES.get(" ".join(str(name).upper().split()))


def tr_proxy(dates, close, div_yield):
    """TR_t = TR_t-1 * (P_t / P_t-1 + yield% / 100 * calendar_days / 365)."""
    s = pd.DataFrame({"date": pd.to_datetime(dates), "close": close, "y": div_yield}).reset_index(drop=True)
    y = s["y"].ffill().bfill().fillna(0) / 100
    step = s["close"] / s["close"].shift() + y * s["date"].diff().dt.days / 365
    step.iloc[0] = 1
    return (step.cumprod() * s["close"].iloc[0]).to_numpy()


def read_manual(folder: Path) -> pd.DataFrame:
    """niftyindices 'Historical Data > Total Returns Index' CSV exports."""
    frames = []
    for path in sorted(folder.glob("*.csv")) if folder.exists() else []:
        df = pd.read_csv(path, thousands=",")
        cols = {c.strip().lower(): c for c in df.columns}
        date = cols.get("date") or cols.get("historicaldate")
        tri = next((cols[c] for c in cols if "total return" in c or c in ("tri", "totalreturnsindex")), None)
        name = cols.get("index name") or cols.get("indexname")
        if not (date and tri):
            raise ValueError(f"{path.name}: need a Date column and a Total Returns Index column")
        label = df[name].iloc[0] if name else path.stem.replace("_", " ")
        if not canonical(label):
            raise ValueError(f"{path.name}: unknown index {label!r}")
        frames.append(pd.DataFrame({"date": pd.to_datetime(df[date], dayfirst=True, format="mixed").dt.date,
                                    "index_name": canonical(label), "tr_close": df[tri].astype(float),
                                    "source": "official_manual"}))
    return pd.concat(frames) if frames else pd.DataFrame(columns=["date", "index_name", "tr_close", "source"])
