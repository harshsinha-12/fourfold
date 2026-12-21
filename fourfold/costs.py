"""Charges and taxes from docs/rules.md section 6."""
SLIPPAGE = 0.001
DIVIDEND_TAX = 0.30 * 1.04
STCG, LTCG, CESS = 0.20, 0.125, 1.04
LTCG_EXEMPT = 125_000
CARRY_YEARS = 8


def charges(amount: float, side: str, mult: float = 1.0) -> tuple[float, float]:
    """(total charges, of which STT) for one order. STT is not deductible from a capital gain."""
    brokerage = min(max(0.001 * amount, 5.0), 20.0)
    stt = 0.001 * amount
    exchange = 0.0000307 * amount
    sebi = 0.000002 * amount  # SEBI fee and investor protection fund, 0.0001% each
    stamp = 0.00015 * amount if side == "buy" else 0.0
    depository = 20.0 if side == "sell" and amount >= 100 else 0.0
    gst = 0.18 * (brokerage + exchange + sebi + depository)
    return mult * (brokerage + stt + exchange + sebi + stamp + depository + gst), mult * stt


def fiscal_year(d) -> int:
    """Indian financial year, named by the calendar year it starts in."""
    return d.year if d.month >= 4 else d.year - 1


class GainsTax:
    """Capital gains by financial year with loss set-off and carry forward."""

    def __init__(self):
        self.short = self.long = 0.0
        self.carried: list[list] = []  # [year, amount of loss, is_long]

    def add(self, gain: float, long_term: bool):
        if long_term:
            self.long += gain
        else:
            self.short += gain

    def close_year(self, year: int) -> float:
        short, long_ = self.short, self.long
        self.short = self.long = 0.0
        if short < 0 < long_:  # a short term loss may offset long term gains, not the reverse
            used = min(-short, long_)
            short, long_ = short + used, long_ - used
        self.carried = [c for c in self.carried if year - c[0] <= CARRY_YEARS and c[1] > 0]
        for loss in self.carried:
            if not loss[2]:
                used = min(loss[1], max(short, 0))
                short, loss[1] = short - used, loss[1] - used
            used = min(loss[1], max(long_, 0))
            long_, loss[1] = long_ - used, loss[1] - used
        if short < 0:
            self.carried.append([year, -short, False])
        if long_ < 0:
            self.carried.append([year, -long_, True])
        return (STCG * max(short, 0) + LTCG * max(long_ - LTCG_EXEMPT, 0)) * CESS
