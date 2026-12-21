"""Resumable, cached, rate-limited downloader for NSE's published archive files.

Only static files on the archive host are fetched. No /api/ calls, no cookie or
anti-bot workarounds. A 403 aborts the run instead of being retried.
NSE's terms restrict automated collection; see README before running.
"""
import datetime as dt
import sys
import time

import requests

from . import config as c

MISS_GRACE_DAYS = 7  # a 404 this recent may just mean "not published yet"


class Blocked(RuntimeError):
    pass


def bhav_source(d: dt.date) -> tuple[str, str]:
    """(url, cache path) of the equity bhavcopy for a date."""
    if d <= c.LAST_OLD_BHAV:
        mon = d.strftime("%b").upper()
        name = f"cm{d:%d}{mon}{d:%Y}bhav.csv.zip"
        url = f"{c.ARCHIVE}/content/historical/EQUITIES/{d.year}/{mon}/{name}"
    else:
        url = f"{c.ARCHIVE}/content/cm/BhavCopy_NSE_CM_0_0_0_{d:%Y%m%d}_F_0000.csv.zip"
    return url, f"bhav/{d.year}/{d:%Y%m%d}.zip"


def pr_source(d):
    return f"{c.ARCHIVE}/archives/equities/bhavcopy/pr/PR{d:%d%m%y}.zip", f"pr/{d.year}/{d:%Y%m%d}.zip"


def ind_source(d):
    return f"{c.ARCHIVE}/content/indices/ind_close_all_{d:%d%m%Y}.csv", f"ind/{d.year}/{d:%Y%m%d}.csv"


REFERENCE = {
    "symbolchange.csv": "/content/equities/symbolchange.csv",
    "namechange.csv": "/content/equities/namechange.csv",
    "EQUITY_L.csv": "/content/equities/EQUITY_L.csv",
    "delisted.xlsx": "/content/equities/delisted.xlsx",
    "ind_nifty200list.csv": "/content/indices/ind_nifty200list.csv",
    "ind_nifty500list.csv": "/content/indices/ind_nifty500list.csv",   # industry labels for sector caps
}


class Fetcher:
    def __init__(self, root=None, interval=c.MIN_INTERVAL, session=None):
        self.root = root or c.RAW
        self.interval = interval
        self.session = session or requests.Session()
        self.session.headers["User-Agent"] = c.USER_AGENT
        self._last = 0.0
        self.stats = {"cached": 0, "downloaded": 0, "missing": 0, "failed": 0}

    def _get(self, url):
        for attempt in range(5):
            time.sleep(max(0.0, self._last + self.interval - time.monotonic()))
            self._last = time.monotonic()
            try:
                r = self.session.get(url, timeout=30)
            except requests.RequestException:
                time.sleep(2 ** attempt)
                continue
            if r.status_code == 403:
                raise Blocked(f"403 for {url}: stopping, do not work around this")
            if r.status_code == 429 or r.status_code >= 500:
                time.sleep(5 * 2 ** attempt)
                continue
            return r
        return None

    def fetch(self, url, rel, date=None, refresh=False):
        """Return the cached path, or None if the file does not exist upstream."""
        path = self.root / rel
        miss = path.with_name(path.name + ".404")
        if not refresh:
            if path.exists():
                self.stats["cached"] += 1
                return path
            if miss.exists():
                self.stats["missing"] += 1
                return None
        r = self._get(url)
        if r is None or r.status_code not in (200, 404):
            self.stats["failed"] += 1
            print(f"FAILED {url}", file=sys.stderr)
            return None
        path.parent.mkdir(parents=True, exist_ok=True)
        if r.status_code == 404:
            self.stats["missing"] += 1
            if date and (dt.date.today() - date).days > MISS_GRACE_DAYS:
                miss.touch()
            return None
        ok = r.content[:2] == b"PK" if rel.endswith((".zip", ".xlsx")) else not r.content.lstrip()[:1] == b"<"
        if not ok:
            self.stats["failed"] += 1
            print(f"BAD CONTENT {url}", file=sys.stderr)
            return None
        tmp = path.with_name(path.name + ".part")
        tmp.write_bytes(r.content)
        tmp.replace(path)  # atomic, so an interrupted run never leaves a half file
        self.stats["downloaded"] += 1
        return path


def days(start, end):
    for i in range((end - start).days + 1):
        yield start + dt.timedelta(i)


def run(start=c.START, end=None, fetcher=None):
    end = end or dt.date.today()
    f = fetcher or Fetcher()
    for name, url in REFERENCE.items():
        f.fetch(c.ARCHIVE + url, f"reference/{name}", refresh=True)
    # Every calendar day is tried: NSE holds occasional weekend sessions.
    for d in days(start, end):
        if f.fetch(*bhav_source(d), date=d):
            if d >= c.PR_FIRST:
                f.fetch(*pr_source(d), date=d)
            if d >= c.IND_FIRST:
                f.fetch(*ind_source(d), date=d)
        if d.day == 1:
            print(d, f.stats, flush=True)
    print("done", f.stats, flush=True)
    return f.stats
