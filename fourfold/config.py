import datetime as dt
import os
from pathlib import Path

DATA = Path(os.environ.get("FOURFOLD_DATA", Path(__file__).resolve().parents[1] / "data"))
RAW = DATA / "raw"          # downloaded files, never modified
BUILT = DATA / "built"      # parquet outputs, fully reproducible from RAW
MANUAL = DATA / "manual"    # files a human downloads by hand (official TRI CSVs)

START = dt.date(2009, 1, 1)
ARCHIVE = "https://nsearchives.nseindia.com"
LAST_OLD_BHAV = dt.date(2024, 7, 5)   # classic cm bhavcopy stops after this day
PR_FIRST = dt.date(2010, 1, 1)        # PR bundle (corporate actions) starts 2010
IND_FIRST = dt.date(2012, 2, 1)       # daily index close file starts Feb 2012

USER_AGENT = "fourfold-research/0.1 (personal research)"
MIN_INTERVAL = 0.4                    # seconds between requests, single connection
