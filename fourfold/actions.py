"""Parse NSE's free-text corporate action PURPOSE strings and turn them into factors.

A factor is the multiplier applied to every price BEFORE the ex-date so that it is
comparable with prices on and after it.
"""
import re

NUM = r"(\d+(?:\.\d+)?|\.\d+)"
CUR = r"(?:(?:RS|RE|INR)[\s.\-]*)?"
BONUS = re.compile(r"\bBON(?:US|S)?(?:\s+ISSUE)?[\s\-:@.]*(\d+)\s*:\s*(\d+)")
# A bonus named without its ratio. Bonus debentures, preference and DVR shares do not dilute the equity price.
BONUS_WORD = re.compile(r"\bBON(?:US)?\b")
NOT_EQUITY_BONUS = re.compile(r"DEB|NCRPS|DVR")
# "SPL" alone usually means a special dividend; it is a split only when followed by "<face value> TO".
SPLIT_WORD = re.compile(r"SPLIT|SPLT|SPLIY|FV\s*S?PL(?!\w*\s*DIV)|\bFVS\b|SUB[\s\-]?DIVISION|CONSOLIDATION|"
                        r"\bSPL[\s\-.]*R[SE][\s.]*\d+(?:\.\d+)?\s*(?:/-)?\s*TO")
SPLIT = re.compile(rf"(?:FR(?:O)?M\s*|SPLIT\s*|SPLT\s*|CONSOLIDATION\s*|DIVISION\s*)?{CUR}{NUM}\s*(?:/-)?\s*"
                   rf"(?:PER\s*(?:SHARE|SH))?\s*TO\s*{CUR}{NUM}")
RIGHTS_WORD = r"(?<![A-Z])(?:RIGHTS|RGHTS|RHTS|RGTS|RIGHT|RH)(?![A-Z])"  # also matches "RH2:9"
RIGHTS = re.compile(rf"{RIGHTS_WORD}[\s\-:]*(\d+)\s*:\s*(\d+)")
PREMIUM = re.compile(rf"(?:PRM|PREM(?:IUM)?)[\s.@]*{CUR}{NUM}")
DIVIDEND = re.compile(r"DIV(?!ISION)|DVD|DIVD|SPDV")
DEMERGER = re.compile(r"DE-?MERGER|DEMERGR|\bDEMGR")
RESTRUCTURE = re.compile(r"SCHEME|ARRANGEMENT|AMALGAMATION|MERGER|CAP(?:ITAL)?\s*RED|REDUCTION")


def _dividend_text(p: str) -> str:
    """Drop the non-dividend parts of a combined purpose so their numbers are not summed."""
    p = re.sub(r"\bRE\.(?=\d\d(?!\d))", "RE 0.", p)        # "RE.75" is 75 paise
    p = re.sub(r"\b(R[SE])\.", r"\1 ", p)                  # "RE.1" is one rupee, not .1; "RE .75" stays
    p = re.sub(r"(?<=\d),(?=\d{3}\b)", "", p)               # "1,500"
    p = BONUS.sub(" ", p)
    p = re.sub(rf"{RIGHTS_WORD}.*", " ", p)
    p = re.sub(rf"(?:FV\s*SPL\w*|FVSPL\w*|SPLIT|SPLT)(?!\s*DIV).*?TO\s*{CUR}{NUM}", " ", p)
    p = re.sub(rf"(?:\bFVS\b|\bSPL(?=[\s\-.]*{CUR}{NUM}\s*(?:/-)?\s*TO)).*?TO\s*{CUR}{NUM}", " ", p)
    p = re.sub(r"\d+\s*(?:ST|ND|RD|TH)\b", " ", p)          # 2ND INTERIM
    p = re.sub(r"\b\d{1,2}[/\-]\d{1,2}[/\-]\d{2,4}\b", " ", p)  # embedded dates
    p = re.sub(r"(?:FY\s*)?\b20\d\d(?:\s*-\s*\d\d)?\b", " ", p)  # financial years
    return p


def parse_purpose(purpose: str) -> list[dict]:
    """Return zero or more {kind, ...} components found in one PURPOSE string."""
    p = " ".join(str(purpose).upper().split())
    out = []
    if m := BONUS.search(p):
        a, b = int(m[1]), int(m[2])
        if a and b:
            out.append({"kind": "bonus", "a": a, "b": b})
    elif BONUS_WORD.search(p) and not NOT_EQUITY_BONUS.search(p):
        out.append({"kind": "bonus_unparsed"})
    if SPLIT_WORD.search(p):
        if m := SPLIT.search(p):
            old, new = float(m[1]), float(m[2])
            if old > 0 and new > 0 and old != new:
                out.append({"kind": "split", "old_fv": old, "new_fv": new})
        else:
            out.append({"kind": "split_unparsed"})
    if m := RIGHTS.search(p):
        a, b = int(m[1]), int(m[2])
        prem = PREMIUM.search(p)
        if a and b:
            out.append({"kind": "rights", "a": a, "b": b, "premium": float(prem[1]) if prem else None})
    if DIVIDEND.search(p):
        text = _dividend_text(p)
        pct = [float(x) for x in re.findall(rf"{NUM}\s*%", text)]
        amounts = [float(x) for x in re.findall(NUM, re.sub(rf"{NUM}\s*%", " ", text))]
        if amounts or pct:
            out.append({"kind": "dividend", "amount": sum(amounts) if amounts else None,
                        "pct": sum(pct) if pct and not amounts else None})
    if DEMERGER.search(p):
        out.append({"kind": "demerger"})
    elif RESTRUCTURE.search(p):
        out.append({"kind": "restructure"})
    return out


def bonus_factor(a, b):
    """a new shares for every b held."""
    return b / (a + b)


def split_factor(old_fv, new_fv):
    return new_fv / old_fv


def rights_factor(a, b, issue_price, prev_close):
    """a new shares for every b held at issue_price. Uses the theoretical ex-rights price."""
    if not prev_close or issue_price >= prev_close:
        return 1.0  # out of the money rights carry no value to adjust for
    return (b * prev_close + a * issue_price) / ((a + b) * prev_close)


def dividend_factor(amount, prev_close):
    """Total return factor: the dividend is reinvested at the ex-date."""
    if not prev_close or amount <= 0 or amount >= prev_close:
        return 1.0
    return (prev_close - amount) / prev_close


def implied_factor(prev_close, ex_open, min_move):
    """Demergers and schemes: NSE publishes no ratio, so use the market's own ex-date gap."""
    if not prev_close or not ex_open:
        return 1.0
    f = ex_open / prev_close
    return f if abs(f - 1) >= min_move else 1.0


def market_factor(prev_close, ex_open, ex_close, min_move, known=1.0):
    """(factor, method) for a demerger or scheme, net of any split or bonus on the same day.

    The open is preferred. If it shows nothing but the stock still closes more than 40% down, the
    open was not a real price for the new company, so the close is used.
    """
    base = prev_close * known if prev_close else prev_close
    factor = implied_factor(base, ex_open, min_move)
    if factor == 1.0 and base and ex_close and ex_close / base < 0.6:
        return ex_close / base, "market_implied_from_close"
    return factor, "market_implied"


def confirm_ex_index(factor, opens, closes, i, window=10, tol=0.35, move_tol=0.15):
    """Index of the session whose opening gap matches a large split or bonus, else None.

    NSE sometimes moves or cancels an ex-date after publishing it. Factors between 0.75 and 1.33 are too
    small to tell apart from an ordinary day, so they are taken as announced.
    """
    if 0.75 < factor < 1 / 0.75:
        return i

    def error(j):
        return abs(opens[j] / closes[j - 1] / factor - 1)

    if error(i) <= tol:
        return i
    near = [j for j in range(max(1, i - window), min(len(closes), i + window + 1)) if error(j) <= move_tol]
    return min(near, key=lambda j: (abs(j - i), error(j))) if near else None


# Ratios used to recognise an unrecorded split or bonus from the price gap alone.
COMMON_RATIOS = (1 / 10, 1 / 6, 1 / 5, 1 / 4, 1 / 3, 2 / 5, 1 / 2, 3 / 5, 2 / 3)


def infer_ratio(prev_close, ex_close, ex_open=None, tol=0.08, open_tol=0.15):
    """Nearest common split/bonus ratio to a large overnight drop, else None.

    A real split also OPENS near the ratio; a crash usually opens near the old price.
    """
    if not prev_close or not ex_close:
        return None
    r = ex_close / prev_close
    if r > 0.72:
        return None
    best = min(COMMON_RATIOS, key=lambda x: abs(r / x - 1))
    if ex_open and abs(ex_open / prev_close / best - 1) > open_tol:
        return None
    return best if abs(r / best - 1) <= tol else None
