import datetime as dt

import pandas as pd

from fourfold import identity

D = dt.date


def frame(rows):
    return pd.DataFrame(rows, columns=["date", "symbol", "isin"])


def test_chain_of_renames_maps_to_latest_symbol():
    ch = identity.build_changes([("A", "B", D(2012, 1, 1)), ("B", "C", D(2015, 1, 1))])
    ids = identity.assign_ids(frame([(D(2011, 1, 3), "A", None), (D(2013, 1, 3), "B", None),
                                     (D(2016, 1, 4), "C", None)]), ch)
    assert list(ids) == ["C", "C", "C"]


def test_symbol_reused_after_rename_is_a_different_company():
    ch = identity.build_changes([("OLD", "NEW", D(2012, 1, 1))])
    ids = identity.assign_ids(frame([(D(2011, 1, 3), "OLD", None), (D(2012, 6, 1), "NEW", None),
                                     (D(2012, 6, 1), "OLD", None)]), ch)
    assert list(ids) == ["NEW", "NEW", "OLD"]


def test_reused_symbol_after_long_gap_with_new_issuer_is_split():
    ids = identity.assign_ids(frame([(D(2010, 1, 4), "X", "INE111A01011"), (D(2015, 1, 5), "X", "INE999B01019")]), {})
    assert ids.iloc[0] != ids.iloc[1]


def test_face_value_split_changes_isin_but_not_identity():
    ids = identity.assign_ids(frame([(D(2011, 1, 3), "X", "INE111A01011"), (D(2011, 1, 4), "X", "INE111A01029")]), {})
    assert ids.nunique() == 1


def test_unlisted_rename_is_merged_by_isin():
    ids = identity.assign_ids(frame([(D(2013, 1, 1), "OLDCO", "INE111A01011"),
                                     (D(2013, 1, 2), "NEWCO", "INE111A01011")]), {})
    assert list(ids) == ["NEWCO", "NEWCO"]


def test_concurrent_listings_are_not_merged():
    ids = identity.assign_ids(frame([(D(2013, 1, 1), "A", "INE111A01011"), (D(2013, 1, 1), "B", "INE111A01011")]), {})
    assert ids.nunique() == 2
