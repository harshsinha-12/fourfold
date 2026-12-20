import datetime as dt
import io
import zipfile

import pytest

from fourfold import benchmarks, download, parse

D = dt.date


def zipped(tmp_path, name, members):
    p = tmp_path / name
    with zipfile.ZipFile(p, "w") as z:
        for k, v in members.items():
            z.writestr(k, v)
    return p


def test_both_bhavcopy_formats_give_the_same_columns(tmp_path):
    old = zipped(tmp_path, "a.zip", {"a.csv": "SYMBOL,SERIES,OPEN,HIGH,LOW,CLOSE,LAST,PREVCLOSE,TOTTRDQTY,"
                                     "TOTTRDVAL,TIMESTAMP,\nX,EQ,1,2,1,2,2,1,10,20,3-JAN-2005,\n"})
    new = zipped(tmp_path, "b.zip", {"b.csv": "TckrSymb,SctySrs,ISIN,OpnPric,HghPric,LwPric,ClsPric,PrvsClsgPric,"
                                     "TtlTradgVol,TtlTrfVal\nX,EQ,INE1,1,2,1,2,1,10,20\nY,N1,INE2,1,1,1,1,1,1,1\n"})
    a, b = parse.read_bhav(old, D(2005, 1, 3)), parse.read_bhav(new, D(2024, 7, 8))
    assert list(a.columns) == list(b.columns) == parse.PRICE_COLS
    assert list(b.symbol) == ["X"] and a.close.iloc[0] == b.close.iloc[0] == 2


def test_source_switches_on_the_2024_format_change():
    assert "historical/EQUITIES" in download.bhav_source(D(2024, 7, 5))[0]
    assert "BhavCopy_NSE_CM" in download.bhav_source(D(2024, 7, 8))[0]


class FakeSession:
    def __init__(self, status, content=b"PK.."):
        self.headers, self.calls, self.status, self.content = {}, 0, status, content

    def get(self, url, timeout):
        self.calls += 1
        return type("R", (), {"status_code": self.status, "content": self.content})


def test_downloader_is_resumable_and_stops_on_403(tmp_path):
    ok = FakeSession(200)
    f = download.Fetcher(tmp_path, interval=0, session=ok)
    assert f.fetch("u", "a.zip") and f.fetch("u", "a.zip") and ok.calls == 1
    gone = FakeSession(404)
    f = download.Fetcher(tmp_path, interval=0, session=gone)
    assert f.fetch("u", "b.zip", date=D(2010, 1, 1)) is None
    assert f.fetch("u", "b.zip", date=D(2010, 1, 1)) is None and gone.calls == 1
    with pytest.raises(download.Blocked):
        download.Fetcher(tmp_path, interval=0, session=FakeSession(403)).fetch("u", "c.zip")


def test_tr_proxy_adds_yield():
    out = benchmarks.tr_proxy([D(2020, 1, 1), D(2020, 12, 31)], [100, 100], [3.65, 3.65])
    assert out[-1] == pytest.approx(103.65)


def test_manual_total_return_import(tmp_path):
    (tmp_path / "x.csv").write_text('Index Name,Date,Total Returns Index\nNIFTY 200,03 Jan 2020,"1,234.5"\n')
    out = benchmarks.read_manual(tmp_path)
    assert out.tr_close.iloc[0] == 1234.5 and out.index_name.iloc[0] == "Nifty 200"


def test_manual_yearly_exports_are_named_by_folder_and_overlaps_count_once(tmp_path):
    folder = tmp_path / "NIFTY200 MOMENTUM 30"
    folder.mkdir()
    (folder / "data.csv").write_text("Date,Total Returns Index\n31 Dec 2019,100\n01 Jan 2020,101\n")
    (folder / "data (1).csv").write_text("Date,Total Returns Index\n01 Jan 2020,101\n02 Jan 2020,102\n")
    out = benchmarks.read_manual(tmp_path)
    assert list(out.tr_close) == [100, 101, 102] and set(out.index_name) == {"Nifty200 Momentum 30"}
