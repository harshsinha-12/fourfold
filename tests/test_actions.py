import pytest

from fourfold import actions as a


def kinds(s):
    return {x["kind"]: x for x in a.parse_purpose(s)}


@pytest.mark.parametrize("text,old,new", [
    ("FVSPLT FRM RS 10 TO RS 2", 10, 2),
    ("FV SPLT FRM RS10 TO RS5", 10, 5),
    ("FV SPLT FRM RS 10 TO RE 1", 10, 1),
    ("FV SPLIT RS.10 TO RE.1", 10, 1),
    ("FVSPLTFRM RS 100 TO RE 1", 100, 1),
    ("CONSOLIDATION RS10 TO 100", 10, 100),
    ("Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share", 10, 2),
])
def test_split(text, old, new):
    x = kinds(text)["split"]
    assert (x["old_fv"], x["new_fv"]) == (old, new)


@pytest.mark.parametrize("text,amount", [
    ("DIVIDEND-RE.1/- PER SHARE", 1),
    ("AGM/DIV-RS.3.50 PER SHARE", 3.5),
    ("AGM/DIV/SPDV RS15/5", 20),
    ("DIV/SPDV - RS 5 & RS 2.5", 7.5),
    ("AGM/DIV-RS 12.50+SPL 0.50", 13),
    ("FIN DIV RS 6+SPL DIV RS 4", 10),
    ("INT DIV-RS 6 PR SH       ", 6),
    ("2ND INTERIM DIVIDEND RS 2", 2),
    ("AGM/DIVRS120SPLDIVRS155", 275),
])
def test_dividend_amount(text, amount):
    assert kinds(text)["dividend"]["amount"] == pytest.approx(amount)


def test_combined_purposes_do_not_mix_numbers():
    k = kinds("BON1:1/FVSPLTFRMRS5TORS2")
    assert (k["bonus"]["a"], k["bonus"]["b"]) == (1, 1)
    assert (k["split"]["old_fv"], k["split"]["new_fv"]) == (5, 2)
    k = kinds("BON 1:2/SPLIT RS.10TORS.5")
    assert k["bonus"]["b"] == 2 and k["split"]["new_fv"] == 5
    k = kinds("AGM/DIV RS 5/BONUS 1:1")
    assert k["dividend"]["amount"] == 5


@pytest.mark.parametrize("text,old,new,bonus", [
    ("BON 1:1/SPL RS10 TO RS2", 10, 2, (1, 1)),
    ("DIV-2.50/FV SPL RS10TORS2", 10, 2, None),
    ("FV SPL RS.5TORE.1/BON1:1", 5, 1, (1, 1)),
    ("BONS1:1/FV SPLT RS5TO RE1", 5, 1, (1, 1)),
    ("BONUS 2:1/FVS RS.5TORE.1", 5, 1, (2, 1)),
    ("FV SPL-RS10TORS5/BON-2:1", 10, 5, (2, 1)),
])
def test_abbreviated_split_with_bonus(text, old, new, bonus):
    k = kinds(text)
    assert (k["split"]["old_fv"], k["split"]["new_fv"]) == (old, new)
    if bonus:
        assert (k["bonus"]["a"], k["bonus"]["b"]) == bonus


def test_special_dividend_is_not_a_split_and_bonus_at_sign():
    k = kinds("AGM/DIV-FINRE0.5+SPLRE0.5")
    assert "split" not in k and k["dividend"]["amount"] == 1
    assert kinds("BONUS @ 1:1")["bonus"]["a"] == 1
    assert kinds("DIV-2.50/FV SPL RS10TORS2")["dividend"]["amount"] == 2.5


def test_price_gap_confirms_or_moves_an_ex_date():
    closes = [1300, 1330, 1326, 303, 308]
    opens = [1300, 1358, 1306, 265, 320]
    assert a.confirm_ex_index(0.2, opens, closes, 3) == 3
    assert a.confirm_ex_index(0.2, opens, closes, 4) == 3  # announced a day late
    assert a.confirm_ex_index(0.2, [100] * 5, [100] * 5, 2) is None  # cancelled
    assert a.confirm_ex_index(0.9, [100] * 5, [100] * 5, 2) == 2


def test_rights_demerger_and_noise():
    r = kinds("RGHTS 51:290 @PRM RS 73")["rights"]
    assert (r["a"], r["b"], r["premium"]) == (51, 290, 73)
    assert kinds("RIGHTS 6:109 @PREM RS 448")["rights"]["premium"] == 448
    assert "demerger" in kinds("DEMERGER")
    assert "restructure" in kinds("SCHEME OF ARRANGEMENT")
    assert a.parse_purpose("ANNUAL GENERAL MEETING") == []
    assert a.parse_purpose("BUY BACK") == []
    assert "split" not in kinds("AGM/DIV-RS25/SPLDIV-RS10")  # SPL DIV is not a split


def test_factors():
    assert a.bonus_factor(1, 1) == 0.5
    assert a.bonus_factor(1, 2) == pytest.approx(2 / 3)
    assert a.split_factor(10, 2) == 0.2
    assert a.dividend_factor(5, 100) == 0.95
    assert a.dividend_factor(500, 100) == 1.0  # implausible amount ignored
    # 1 new for 4 held at 50 with the stock at 100: TERP = (4*100 + 50) / 5 = 90
    assert a.rights_factor(1, 4, 50, 100) == pytest.approx(0.9)
    assert a.rights_factor(1, 4, 150, 100) == 1.0
    assert a.implied_factor(100, 60, 0.03) == 0.6
    assert a.implied_factor(100, 99, 0.03) == 1.0


def test_infer_ratio():
    assert a.infer_ratio(2194.7, 1063.75) == 0.5
    assert a.infer_ratio(2519.7, 505.95) == 0.2
    assert a.infer_ratio(100, 80) is None
    assert a.infer_ratio(40.3, 23.75, ex_open=36.0) is None  # Satyam, Jan 2009: a crash, not a split
    assert a.infer_ratio(3371.35, 575.0, ex_open=590.0) == pytest.approx(1 / 6)


def test_bonus_with_issue_word_or_no_ratio():
    assert (kinds("BONUS ISSUE 1 : 1")["bonus"]["a"], kinds("BONUS ISSUE 1 : 1")["bonus"]["b"]) == (1, 1)
    assert "bonus_unparsed" in kinds("AGM/DIV-RS 29.50/BONUS")
    for text in ("SCH OF AGMT-BONUS DEB 1:1", "BON 1 DVR : 20 EQ SHARES", "BONUS NCRPS1:116"):
        assert not {"bonus", "bonus_unparsed"} & set(kinds(text))


@pytest.mark.parametrize("text,amount,rights", [
    ("AGM/DIV-RS.2/RH2:9@PRM215", 2, (2, 9, 215)),
    ("DIV-RS1.8/RHTS1:3@PRM30/-", 1.8, (1, 3, 30)),
    ("DIVIDEND-RE .75 PER SHARE", 0.75, None),
    ("DIVIDEND-RE.75 PER SHARE", 0.75, None),
])
def test_rights_abbreviations_and_paise_do_not_inflate_dividends(text, amount, rights):
    got = kinds(text)
    assert got["dividend"]["amount"] == amount
    assert rights == ((got["rights"]["a"], got["rights"]["b"], got["rights"]["premium"]) if rights else None)
