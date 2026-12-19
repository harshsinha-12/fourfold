import datetime as dt

import numpy as np
import pandas as pd
import pytest

from fourfold import adjust, build, membership, validate

D = dt.date


def prices(closes, sid="X", start=D(2020, 1, 6)):
    days = [start + dt.timedelta(i) for i in range(len(closes))]
    c = np.array(closes, dtype=float)
    return pd.DataFrame({"security_id": sid, "symbol": sid, "date": days, "open": c, "high": c, "low": c,
                         "close": c, "volume": 100.0, "value": c * 100})


def test_split_and_dividend_adjustment_keeps_raw_untouched():
    p = prices([200, 200, 100, 95])
    before = p.copy()
    ev = pd.DataFrame({"security_id": ["X", "X"], "ex_date": [p.date[2], p.date[3]],
                       "price_factor": [0.5, 1.0], "div_factor": [1.0, 0.95]})
    out = adjust.adjust(p, ev)
    assert list(out.adj_close) == [100, 100, 100, 95]
    assert list(out.adj_volume) == [200, 200, 100, 100]
    assert list(out.tr_close) == pytest.approx([95, 95, 95, 95])
    pd.testing.assert_frame_equal(p, before)


def test_ex_date_on_non_trading_day_applies_from_next_session():
    f = adjust.cumulative_factor(np.array([D(2020, 1, 3), D(2020, 1, 6)]), np.array([D(2020, 1, 4)]),
                                 np.array([0.5]))
    assert list(f) == [0.5, 1.0]


def acts(rows):
    return pd.DataFrame(rows, columns=["seen", "symbol", "ex_date", "record_date", "purpose"])


def test_repeated_announcements_count_once_and_reschedules_drop_the_old_date():
    raw = acts([(D(2020, 1, 1), "X", D(2020, 1, 9), "", "BONUS 1:1"),
                (D(2020, 1, 2), "X", D(2020, 1, 9), "", "BONUS 1:1"),
                (D(2020, 1, 3), "X", D(2020, 1, 20), "", "BONUS 1:1"),
                (D(2020, 1, 17), "X", D(2020, 1, 20), "", "BONUS 1:1")])
    assert list(build.dedupe_actions(raw).ex_date) == [D(2020, 1, 20)]


def test_ex_date_moved_earlier_drops_the_old_one():
    raw = acts([(D(2012, 1, 20), "X", D(2012, 2, 16), "", "FV SPLIT RS.10 TO RS.2"),
                (D(2012, 2, 14), "X", D(2012, 2, 16), "", "FV SPLIT RS.10 TO RS.2"),
                (D(2012, 2, 15), "X", D(2012, 2, 15), "", "FV SPLIT RS.10 TO RS.2"),
                (D(2012, 2, 16), "X", D(2012, 2, 15), "", "FV SPLIT RS.10 TO RS.2")])
    assert list(build.dedupe_actions(raw).ex_date) == [D(2012, 2, 15)]


def test_split_without_a_price_drop_is_not_applied():
    p = prices([100, 100, 101, 99])
    raw = acts([(D(2020, 1, 6), "X", p.date[2], "", "FV SPLIT RS.10 TO RS.2")])
    ev, unparsed = build.build_events(build.dedupe_actions(raw), p, {}, {})
    assert ev.empty and list(unparsed.reason) == ["no_price_gap_to_confirm"]


def test_build_events_sums_same_day_dividends_and_maps_renamed_symbol():
    p = prices([100, 100, 100], sid="NEW")
    changes = {"OLD": [(D(2021, 1, 1), "NEW")]}
    raw = acts([(D(2020, 1, 6), "OLD", p.date[2], "", "INT DIV RS 3"),
                (D(2020, 1, 6), "OLD", p.date[2], "", "SPL DIV RS 2")])
    ev, unparsed = build.build_events(build.dedupe_actions(raw), p, changes, {})
    assert len(ev) == 1 and ev.div_factor[0] == pytest.approx(0.95) and unparsed.empty


def test_inferred_only_before_pr_archive_or_on_isin_change():
    empty = pd.DataFrame(columns=["security_id", "ex_date", "kind", "symbol", "price_factor", "div_factor",
                                  "method", "purpose"])
    early = prices([200, 100], start=D(2009, 6, 1)).assign(isin=None)
    late = prices([200, 100], start=D(2020, 6, 1)).assign(isin="INE111A01011")
    split = late.assign(isin=["INE111A01011", "INE111A01029"])
    assert len(build.inferred_events(early, empty)) == 1
    assert len(build.inferred_events(late, empty)) == 0
    assert build.inferred_events(split, empty).price_factor.iloc[0] == 0.5


def test_membership_is_point_in_time_and_flags_source():
    days = pd.bdate_range("2020-01-01", "2020-04-10").date
    rows = [(s, d, v) for d in days for s, v in (("BIG", 100), ("MID", 50), ("SMALL", 1))]
    rows += [("LATE", d, 10_000) for d in days if d >= D(2020, 4, 1)]  # must not leak into earlier months
    p = pd.DataFrame(rows, columns=["security_id", "date", "value"])
    m = membership.build(p, official={D(2020, 2, 28): {"SMALL"}}, size=2, lookback=20)
    feb = m[m.as_of == D(2020, 2, 28)]
    assert set(zip(feb.security_id, feb.source)) == {("SMALL", "official_ffix_cnx100"), ("BIG", "proxy_traded_value")}
    assert feb.effective_from.iloc[0] == D(2020, 3, 2)
    assert "LATE" not in set(m.security_id)


def test_index_rebuild_matches_when_returns_are_right():
    days = [D(2020, 1, 1), D(2020, 1, 2), D(2020, 1, 3)]
    ret = pd.DataFrame({"A": [np.nan, 0.10, 0.0], "B": [np.nan, 0.0, 0.10]}, index=days)
    w = pd.DataFrame({"date": [days[0]] * 2 + [days[1]] * 2, "security_id": ["A", "B"] * 2, "weight": [50, 50] * 2})
    official = pd.Series([100, 105, 110.25], index=days)
    res, cov = validate.rebuild_index(w, ret, official)
    assert cov == 1 and res.rebuilt.tolist() == pytest.approx(res.official.tolist())


def build_one(closes, purposes, ex_index=2):
    p = prices(closes)
    raw = acts([(D(2020, 1, 6), "X", p.date[ex_index], "", x) for x in purposes])
    return build.build_events(build.dedupe_actions(raw), p, {}, {})


@pytest.mark.parametrize("purpose,kind", [("AGM/DIV-RS 29.50/BONUS", "bonus"), ("FV SPLT FRM RS 10/- TO RS", "split")])
def test_missing_ratio_is_read_from_the_price_gap(purpose, kind):
    ev, unparsed = build_one([200, 200, 101, 100], [purpose])
    got = ev[ev.kind == kind]
    assert list(got.price_factor) == [0.5] and list(got.method) == ["ratio_from_price"] and unparsed.empty


def test_missing_ratio_without_a_price_gap_is_reported_not_guessed():
    ev, unparsed = build_one([200, 200, 199, 198], ["FV SPLT FRM RS 10/- TO RS"])
    assert ev.empty and list(unparsed.reason) == ["split_without_ratio"]


def test_demerger_on_a_bonus_day_does_not_count_the_bonus_twice():
    ev, _ = build_one([300, 300, 150, 150], ["BONUS 1:2", "DEMERGER"])
    assert np.prod(ev.price_factor) == pytest.approx(0.5)


def test_demerger_that_the_open_missed_is_taken_from_the_close():
    p = prices([637, 637, 110, 112])
    p.loc[2, "open"] = 573
    raw = acts([(D(2020, 1, 6), "X", p.date[2], "", "SCHEME OF ARRANGEMENT")])
    ev, _ = build.build_events(build.dedupe_actions(raw), p, {}, {})
    assert list(ev.method) == ["market_implied_from_close"] and ev.price_factor[0] == pytest.approx(110 / 637)


def test_consolidation_is_only_applied_on_the_date_the_price_rose():
    closes = [5] * 15 + [10] * 3
    p = prices(closes)
    raw = acts([(D(2020, 1, 6), "X", p.date[2], "", "CONSOLIDATION RS5 TO RS10"),
                (D(2020, 1, 6), "X", p.date[15], "", "CONSOLIDATION-RS5 TO RS10")])
    ev, unparsed = build.build_events(build.dedupe_actions(raw), p, {}, {})
    assert list(ev.ex_date) == [p.date[15]] and list(unparsed.reason) == ["no_price_gap_to_confirm"]
