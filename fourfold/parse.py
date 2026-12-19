"""Readers for NSE's archive formats. All return plain DataFrames."""
import csv
import datetime as dt
import io
import zipfile
from pathlib import Path

import pandas as pd

EQUITY_SERIES = ("EQ", "BE", "BZ")  # BE and BZ are trade-to-trade: dropping them would bias survivors
PRICE_COLS = ["date", "symbol", "series", "isin", "open", "high", "low", "close", "prevclose", "volume", "value"]

_OLD = {"SYMBOL": "symbol", "SERIES": "series", "ISIN": "isin", "OPEN": "open", "HIGH": "high", "LOW": "low",
        "CLOSE": "close", "PREVCLOSE": "prevclose", "TOTTRDQTY": "volume", "TOTTRDVAL": "value"}
_UDIFF = {"TckrSymb": "symbol", "SctySrs": "series", "ISIN": "isin", "OpnPric": "open", "HghPric": "high",
          "LwPric": "low", "ClsPric": "close", "PrvsClsgPric": "prevclose", "TtlTradgVol": "volume",
          "TtlTrfVal": "value"}


def file_date(path: Path) -> dt.date:
    return dt.datetime.strptime(path.name[:8], "%Y%m%d").date()


def _members(z: zipfile.ZipFile, prefix: str):
    return [n for n in z.namelist() if n.split("/")[-1].lower().startswith(prefix) and n.lower().endswith(".csv")]


def _rows(z, name):
    text = z.read(name).decode("latin1")
    reader = csv.reader(io.StringIO(text))
    header = [h.strip() for h in next(reader, [])]
    for row in reader:
        yield {h: v.strip() for h, v in zip(header, row) if h}


def read_bhav(source, date: dt.date) -> pd.DataFrame:
    """Old cm bhavcopy or 2024+ UDiFF, normalised to PRICE_COLS."""
    with zipfile.ZipFile(source) as z:
        with z.open(z.namelist()[0]) as fh:
            df = pd.read_csv(fh, skipinitialspace=True, dtype=str)
    mapping = _UDIFF if "TckrSymb" in df.columns else _OLD
    df = df.rename(columns=mapping)
    if "isin" not in df.columns:
        df["isin"] = None
    df["symbol"] = df["symbol"].str.strip()
    df["series"] = df["series"].str.strip()
    df = df[df["series"].isin(EQUITY_SERIES)].copy()
    for col in ("open", "high", "low", "close", "prevclose", "volume", "value"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["date"] = date
    # EQ sorts after BE and before BZ, so rank explicitly to keep the main series.
    df["_rank"] = df["series"].map({s: i for i, s in enumerate(EQUITY_SERIES)})
    df = df.sort_values("_rank").drop_duplicates("symbol")
    return df[PRICE_COLS]


def _ddmmyyyy(s):
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%d-%b-%Y", "%Y-%m-%d", "%d %b %Y"):
        try:
            return dt.datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    return None


def read_pr(source, date: dt.date) -> dict:
    """Corporate actions (Bc), index closes (Pd) and index constituents (ffix) from a PR bundle."""
    out = {"actions": [], "index": [], "weights": []}
    with zipfile.ZipFile(source) as z:
        for name in _members(z, "bc"):
            for r in _rows(z, name):
                ex = _ddmmyyyy(r.get("EX_DT", ""))
                if ex and r.get("SERIES") in EQUITY_SERIES:
                    out["actions"].append((date, r["SYMBOL"], ex, r.get("RECORD_DT", ""),
                                           " ".join(r.get("PURPOSE", "").split())))
        for name in _members(z, "pd"):
            for r in _rows(z, name):
                if r.get("IND_SEC") == "Y" and r.get("SECURITY"):
                    out["index"].append((date, r["SECURITY"], r.get("CLOSE_PRICE")))
        for name in _members(z, "ffix"):
            for r in _rows(z, name):
                if r.get("INDEX_FLG") and r.get("SYMBOL"):
                    out["weights"].append((date, r["INDEX_FLG"], r["SYMBOL"], r.get("ISSUE_CAP"),
                                           r.get("INVESTIBLE_FACTOR"), r.get("WEIGHTAGE")))
    return out


def read_ind_close(path: Path, date: dt.date) -> pd.DataFrame:
    df = pd.read_csv(path, skipinitialspace=True)
    df.columns = [c.strip() for c in df.columns]
    return pd.DataFrame({
        "date": date,
        "index_name": df["Index Name"].str.strip(),
        "close": pd.to_numeric(df["Closing Index Value"], errors="coerce"),
        "div_yield": pd.to_numeric(df.get("Div Yield"), errors="coerce"),
    })


def read_symbol_changes(path: Path) -> list[tuple]:
    """symbolchange.csv: company, old symbol, new symbol, effective date (header may be absent)."""
    out = []
    for row in csv.reader(io.StringIO(path.read_text(encoding="latin1"))):
        if len(row) >= 4 and (eff := _ddmmyyyy(row[3].strip().title())):
            out.append((row[1].strip(), row[2].strip(), eff))
    return out


def read_delisted(path: Path) -> pd.DataFrame:
    import openpyxl

    wb = openpyxl.load_workbook(path, read_only=True)
    out = []
    for ws in wb:
        rows = ws.iter_rows(values_only=True)
        header = [str(h).strip() if h else "" for h in next(rows, [])]
        if "Symbol" not in header or "Delisted Date" not in header:
            continue
        i, j = header.index("Symbol"), header.index("Delisted Date")
        k = header.index("Type of Delisting") if "Type of Delisting" in header else None
        for r in rows:
            if r[i] and isinstance(r[j], dt.datetime):
                out.append((str(r[i]).strip(), r[j].date(), str(r[k]).strip() if k is not None and r[k] else None))
    return pd.DataFrame(out, columns=["symbol", "delisted_date", "delisting_type"])
