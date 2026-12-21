"""Day by day simulation of one portfolio. Rules: docs/rules.md."""
import datetime as dt
import math
import random
from dataclasses import dataclass, field

import numpy as np

from . import costs
from .market import Market, Params

START_CASH = 200_000.0
MAX_STOCKS = 15
MAX_WEIGHT = 0.10
TRIM_ABOVE = 0.125
MAX_SECTOR = 0.30
MAX_NEW = 5
PRICE_CAP = 20_000
BUY_RETRY = 5
STALE_SESSIONS = 10
STALE_HAIRCUT = 0.20
BRAKE_FALL = 0.15
BRAKE_DAYS = 28
CIRCUIT_MOVE = 0.019


@dataclass
class Position:
    shares: int
    cost: float
    bought: dt.date


@dataclass
class Order:
    side: str
    j: int
    amount: float = 0.0   # buys: rupees to spend
    shares: int = 0       # sells
    reason: str = ""
    age: int = 0


@dataclass
class Result:
    daily: list = field(default_factory=list)        # (date, value, cash, stocks)
    trades: list = field(default_factory=list)
    decisions: list = field(default_factory=list)
    rankings: list = field(default_factory=list)
    holdings: list = field(default_factory=list)
    counterfactual: list = field(default_factory=list)
    taxes: list = field(default_factory=list)
    stale_exits: list = field(default_factory=list)
    realizations: list = field(default_factory=list)
    counts: dict = field(default_factory=dict)       # t -> (stocks sold, stocks bought)
    attribution: dict = field(default_factory=dict)  # j -> pnl, dividends, charges, tax
    final_value: float = 0.0
    start: dt.date = None
    end: dt.date = None

    @property
    def cagr(self) -> float:
        years = (self.end - self.start).days / 365.25
        return (max(self.final_value, 1) / START_CASH) ** (1 / years) - 1

    @property
    def max_drawdown(self) -> float:
        v = np.array([row[1] for row in self.daily])
        return float((1 - v / np.maximum.accumulate(v)).max())


def decision_days(dates: list, weekly: bool) -> set:
    key = (lambda d: d.isocalendar()[:2]) if weekly else (lambda d: (d.year, d.month))
    return {i for i in range(len(dates) - 1) if key(dates[i]) != key(dates[i + 1])}


class Portfolio:
    start_cash = START_CASH

    def __init__(self, market: Market, params: Params, cost_mult=1.0, cash_rate=0.0, pool=None, counts=None,
                 seed=0, record=True):
        """pool/counts select a random run: "top30" or "all", copying another run's trade counts."""
        self.m, self.p = market, params
        self.mult, self.cash_rate, self.pool, self.follow = cost_mult, cash_rate, pool, counts
        self.rng = random.Random(seed)
        self.record = self.track_fills = record
        self.preserve_action_basis = False
        self.record_realizations = False
        self.cash = self.start_cash
        self.held: dict[int, Position] = {}
        self.orders: list[Order] = []
        self.tax = costs.GainsTax()
        self.tax_due = 0.0
        self.year = None
        self.peak, self.blocked_until = self.start_cash, None
        self.ever_bought = False
        self.last_trade: dict[int, int] = {}
        self.out = Result()
        self.year_gains: dict[int, float] = {}
        self.last_decision = None

    # bookkeeping
    def attr(self, j, key, amount):
        row = self.out.attribution.setdefault(j, {"pnl": 0.0, "dividends": 0.0, "charges": 0.0, "tax": 0.0})
        row[key] += amount

    def value(self, t) -> float:
        return self.cash - self.tax_due + sum(x.shares * self.m.last[t, j] for j, x in self.held.items())

    def book_sale(self, t, j, shares, price, reason):
        pos, day = self.held[j], self.m.dates[t]
        gross = shares * price
        fee, stt = costs.charges(gross, "sell", self.mult)
        basis = pos.cost * shares / pos.shares
        gain = gross - (fee - stt) - basis
        long_term = self.long_term(pos.bought, day)
        self.tax.add(gain, long_term)
        if self.record_realizations:
            self.out.realizations.append((day, self.m.ids[j], shares, basis, gain, long_term))
        self.year_gains[j] = self.year_gains.get(j, 0.0) + gain
        self.cash += gross - fee
        self.attr(j, "pnl", gross)
        self.attr(j, "charges", fee)
        pos.cost -= basis
        pos.shares -= shares
        if pos.shares <= 0:
            del self.held[j]
        if self.track_fills:
            self.out.trades.append((day, self.m.ids[j], "sell", shares, price, fee, reason))

    def long_term(self, bought, sold):
        return sold > bought + dt.timedelta(days=365)

    def locked(self, t, j, side) -> bool:
        m = self.m
        if m.high[t, j] != m.low[t, j]:
            return False
        ev = m.events.get(t, {}).get(j)
        previous = m.last[t - 1, j] * (ev[0] if ev else 1.0)
        move = m.open[t, j] / previous - 1
        return move >= CIRCUIT_MOVE if side == "buy" else move <= -CIRCUIT_MOVE

    # daily steps
    def apply_events(self, t):
        for j, (factor, dividend, previous) in self.m.events.get(t, {}).items():
            pos = self.held.get(j)
            if not pos:
                continue
            if dividend > 0:
                received = pos.shares * dividend * (1 - costs.DIVIDEND_TAX)
                self.cash += received
                self.attr(j, "dividends", pos.shares * dividend)
                self.attr(j, "tax", pos.shares * dividend * costs.DIVIDEND_TAX)
            if factor != 1:
                new = pos.shares / factor
                whole = math.floor(new + 1e-9)
                fraction = (new - whole) * previous * factor
                self.cash += fraction
                if not self.preserve_action_basis:
                    pos.cost -= fraction
                self.attr(j, "pnl", fraction)
                for o in self.orders:
                    if o.j == j and o.side == "sell":
                        o.shares = math.floor(o.shares / factor + 1e-9)
                pos.shares = whole
                if not whole:
                    del self.held[j]

    def fill(self, t):
        waiting = []
        for o in sorted(self.orders, key=lambda o: o.side != "sell"):  # sells first
            price = self.m.open[t, o.j]
            if o.side == "sell" and o.j not in self.held:
                continue
            if np.isnan(price) or self.locked(t, o.j, o.side):
                o.age += 1
                if o.side == "sell" or o.age < BUY_RETRY:
                    waiting.append(o)
                continue
            if o.side == "sell":
                shares = min(o.shares, self.held[o.j].shares)
                if shares:
                    self.book_sale(t, o.j, shares, price * (1 - costs.SLIPPAGE * self.mult), o.reason)
                continue
            if o.j not in self.held and len(self.held) >= MAX_STOCKS:
                continue
            price *= 1 + costs.SLIPPAGE * self.mult
            shares = math.floor(self.buy_budget(t, o, price) / price)
            while shares and shares * price + costs.charges(shares * price, "buy", self.mult)[0] > self.cash:
                shares -= 1
            if not shares:
                continue
            gross = shares * price
            fee, stt = costs.charges(gross, "buy", self.mult)
            self.cash -= gross + fee
            self.held[o.j] = Position(shares, gross + fee - stt, self.m.dates[t])
            self.attr(o.j, "pnl", -gross)
            self.attr(o.j, "charges", fee)
            self.last_trade[o.j] = t
            self.ever_bought = True
            if self.track_fills:
                self.out.trades.append((self.m.dates[t], self.m.ids[o.j], "buy", shares, price, fee, o.reason))
        self.orders = waiting

    def buy_budget(self, t, order, price):
        return min(order.amount, max(self.cash, 0))

    def exit_stale(self, t):
        for j in list(self.held):
            if not np.isnan(self.m.close[t, j]):
                self.last_trade[j] = t
            elif t - self.last_trade.get(j, t) >= STALE_SESSIONS:
                price = self.m.last[t, j] * (1 - STALE_HAIRCUT)
                self.out.stale_exits.append((self.m.dates[t], self.m.ids[j], price))
                self.book_sale(t, j, self.held[j].shares, price, "stopped trading")

    def roll_tax_year(self, t):
        year = costs.fiscal_year(self.m.dates[t])
        if self.year is None:
            self.year = year
        if year != self.year:
            self.settle_year(self.year)
            self.year = year

    def settle_year(self, year):
        owed = self.tax.close_year(year)
        positive = sum(g for g in self.year_gains.values() if g > 0)
        for j, g in self.year_gains.items():
            if g > 0 and positive:
                self.attr(j, "tax", owed * g / positive)
        self.year_gains = {}
        self.tax_due += owed
        if owed and self.record:
            self.out.taxes.append((year, owed))

    # decisions
    def choose(self, t, ranking, keep, allowed):
        """(extra sells, buys) for this decision."""
        p, m = self.p, self.m
        affordable = lambda j: m.last[t, j] < PRICE_CAP
        if self.pool:
            sells, buys = self.follow.get(t, (0, 0))
            out = self.rng.sample(sorted(self.held), min(sells, len(self.held)))
            names = ranking.order[:30] if self.pool == "top30" else ranking.order
            names = [j for j in names if j not in self.held and affordable(j)]
            room = MAX_STOCKS - (len(self.held) - len(out))
            buys = min(buys, room, len(names)) if allowed else 0
            return {j: "random" for j in out}, self.rng.sample(names, max(buys, 0))
        if not allowed or (p.market_filter and not m.index_above(t, p.sma)):
            return {}, []
        names = [j for j in ranking.order[:p.buy_rank]
                 if ranking.above_sma[j] and j not in self.held and affordable(j)]
        room = MAX_STOCKS - len(keep)
        limit = room if not self.ever_bought else min(MAX_NEW, room)
        return {}, names[:max(limit, 0)]

    def decide(self, t):
        m, p, day = self.m, self.p, self.m.dates[t]
        ranking = m.rank(t, p)
        self.cash -= self.tax_due
        self.tax_due = 0.0
        sells = {}
        if not self.pool:
            for j in self.held:
                if j not in ranking.rank:
                    sells[j] = "no longer qualifies"
                elif ranking.rank[j] > p.sell_rank:
                    sells[j] = f"rank {ranking.rank[j]}"
                elif not ranking.above_sma[j]:
                    sells[j] = f"below {p.sma} day average"
        allowed = self.blocked_until is None or day >= self.blocked_until
        random_sells, buys = self.choose(t, ranking, [j for j in self.held if j not in sells], allowed)
        sells.update(random_sells)
        keep = [j for j in self.held if j not in sells]
        total = self.value(t)
        orders = [Order("sell", j, shares=self.held[j].shares, reason=r) for j, r in sells.items()]
        worth = {j: self.held[j].shares * m.last[t, j] for j in keep}
        if p.trim:
            for j in keep:
                if worth[j] > TRIM_ABOVE * total:
                    shares = math.floor((worth[j] - MAX_WEIGHT * total) / m.last[t, j])
                    if shares:
                        orders.append(Order("sell", j, shares=shares, reason="trim to 10%"))
                        worth[j] -= shares * m.last[t, j]
        vol = {j: ranking.vol.get(j, 0.3) for j in list(keep) + buys}
        inverse = sum(1 / v for v in vol.values())
        sector_used: dict = {}
        for j in keep:
            sector_used[m.sector[j]] = sector_used.get(m.sector[j], 0) + worth[j]
        for j in buys:
            weight = min(MAX_WEIGHT, (1 / vol[j]) / inverse)
            sector = m.sector[j]
            if sector is not None:
                weight = min(weight, MAX_SECTOR - sector_used.get(sector, 0) / total)
            if weight <= 0:
                continue
            sector_used[sector] = sector_used.get(sector, 0) + weight * total
            orders.append(Order("buy", j, amount=weight * total,
                                reason=f"rank {ranking.rank[j]}" if not self.pool else "random"))
        short = -(self.cash + sum(o.shares * m.last[t, o.j] for o in orders if o.side == "sell"))
        if short > 0 and keep:
            j = max(keep, key=worth.get)
            shares = min(math.ceil(short * 1.01 / m.last[t, j]), self.held[j].shares)
            orders.append(Order("sell", j, shares=shares, reason="pay tax"))
        # Unfilled sells carry over; unfilled buys are replaced by this decision.
        ordered = {o.j for o in orders if o.side == "sell"}
        self.orders = [o for o in self.orders if o.side == "sell" and o.j not in ordered] + orders
        self.out.counts[t] = (len(sells), sum(o.side == "buy" for o in orders))
        if self.record:
            self.log_decision(t, ranking, orders)

    def log_decision(self, t, ranking, orders):
        m, day = self.m, self.m.dates[t]
        acted = {o.j for o in orders}
        for o in orders:
            self.out.decisions.append((day, m.ids[o.j], o.side, o.reason))
        for j in self.held:
            if j not in acted:
                self.out.decisions.append((day, m.ids[j], "hold", f"rank {ranking.rank.get(j)}"))
        if not orders:
            self.out.decisions.append((day, None, "none", "no trades"))
        for j in ranking.order:
            self.out.rankings.append((day, m.ids[j], ranking.rank[j], ranking.score[j], ranking.vol[j],
                                      ranking.above_sma[j]))

    def without_trades(self, start, end) -> float:
        """Value at `end` of what was held at `start`, had nothing been traded."""
        cash, held = self.last_decision[1], dict(self.last_decision[2])
        for t in range(start + 1, end + 1):
            for j, (factor, dividend, previous) in self.m.events.get(t, {}).items():
                if j in held:
                    cash += held[j] * dividend * (1 - costs.DIVIDEND_TAX)
                    held[j] = held[j] / factor
        return cash + sum(n * self.m.last[end, j] for j, n in held.items())

    def run(self, first: int, last: int) -> Result:
        """first is the first decision session (all cash), last the final valuation session."""
        m = self.m
        days = decision_days(m.dates, self.p.weekly) | {first}
        weeks = decision_days(m.dates, True)
        self.out.start, self.out.end = m.dates[first], m.dates[last]
        for t in range(first, last + 1):
            day = m.dates[t]
            if t > first:
                self.roll_tax_year(t)
                self.apply_events(t)
                self.fill(t)
                if self.cash > 0 and self.cash_rate:
                    self.cash *= (1 + self.cash_rate) ** ((day - m.dates[t - 1]).days / 365)
                self.exit_stale(t)
            total = self.value(t)
            self.out.daily.append((day, total, self.cash, len(self.held)))
            if self.record:
                self.out.holdings += [(day, m.ids[j], x.shares, float(m.last[t, j])) for j, x in self.held.items()]
            if t in weeks:
                self.peak = max(self.peak, total)
                if total <= self.peak * (1 - BRAKE_FALL):
                    self.blocked_until = day + dt.timedelta(days=BRAKE_DAYS)
                    self.peak = total
            if t in days and t < last:
                if self.record:
                    if self.last_decision:
                        self.out.counterfactual.append(
                            (m.dates[self.last_decision[0]], day, self.without_trades(self.last_decision[0], t),
                             total))
                    self.last_decision = (t, self.cash - self.tax_due,
                                          {j: x.shares for j, x in self.held.items()})
                self.decide(t)
        self.liquidate(last)
        return self.out

    def liquidate(self, t):
        for j in list(self.held):
            self.book_sale(t, j, self.held[j].shares, self.m.last[t, j] * (1 - costs.SLIPPAGE * self.mult),
                           "end of test")
        self.settle_year(self.year if self.year is not None else costs.fiscal_year(self.m.dates[t]))
        self.cash -= self.tax_due
        self.tax_due = 0.0
        self.out.final_value = self.cash
