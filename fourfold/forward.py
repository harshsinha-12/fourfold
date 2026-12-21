"""The forward policy uses the v1 execution and tax engine without final liquidation."""
import calendar
from copy import copy
import datetime as dt
import math

import numpy as np

from . import ai, costs
from .engine import (BRAKE_DAYS, BRAKE_FALL, MAX_NEW, MAX_SECTOR, MAX_STOCKS, MAX_WEIGHT,
                     PRICE_CAP, TRIM_ABOVE, Order, Portfolio, Result)
from .ledger import stable
from .together import Groups



def long_term(bought, sold):
    year = bought.year + 1
    anniversary = bought.replace(year=year, day=min(bought.day, calendar.monthrange(year, bought.month)[1]))
    return sold > anniversary


PAPER_CASH = 250_000.0  # per competitor, forward test only; the v1 backtest keeps START_CASH


def coarse(x):
    """Six decimals for sealed scores: later back-adjustments move the last digits."""
    return None if x is None else round(x, 6)


class PaperPortfolio(Portfolio):
    start_cash = PAPER_CASH

    def __init__(self, market, params, together=None, manager=False, **kwargs):
        super().__init__(market, params, **kwargs)
        self.track_fills = self.preserve_action_basis = True
        self.record_realizations = self.record
        self.rule = together
        self.manager = manager
        self.model_cost = 0.0
        self.tax_payable = False
        self.group_cache = {}
        self.baseline = None

    def groups(self, t):
        if t not in self.group_cache:
            key = ("groups", t, self.rule.level)
            if key not in self.m._cache:
                self.m._cache[key] = Groups(self.m, t, self.rule.level)
            self.group_cache[t] = self.m._cache[key]
        return self.group_cache[t]

    def pay_tax(self):
        if self.tax_payable:
            paid = min(max(self.cash, 0), self.tax_due)
            self.cash -= paid
            self.tax_due -= paid
            self.tax_payable = self.tax_due > 0

    def open_worth(self, t):
        return {j: h.shares * (self.m.open[t, j] if np.isfinite(self.m.open[t, j]) else self.m.last[t - 1, j])
                for j, h in self.held.items()}

    def buy_budget(self, t, order, price):
        self.pay_tax()
        j = order.j
        if j in self.held or self.tax_payable or self.m.open[t, j] >= PRICE_CAP:
            return 0.0
        if self.blocked_until is not None and self.m.dates[t] < self.blocked_until:
            return 0.0
        worth = self.open_worth(t)
        nav = self.cash - self.tax_due - self.model_cost + sum(worth.values())
        budget = min(super().buy_budget(t, order, price), self.cash - self.model_cost, MAX_WEIGHT * nav)
        used = 0.0
        sector = self.m.sector[j]
        if sector is not None:
            used = sum(v for k, v in worth.items() if self.m.sector[k] == sector)
            budget = min(budget, MAX_SECTOR * nav - used)
        if self.rule:
            budget = self.groups(t - order.age - 1).budget(j, worth, nav, budget, self.rule)
            if math.floor(max(0, budget) / price) * price < self.rule.minimum * nav:
                return 0.0
        opening = self.m.open[t, j]
        for shares in range(math.floor(max(0, budget) / price), 0, -1):
            gross = shares * price
            fee = costs.charges(gross, "buy", self.mult)[0]
            marked = shares * opening
            after = nav - fee - (gross - marked)
            if gross + fee > self.cash - self.model_cost or marked > MAX_WEIGHT * after:
                continue
            if sector is not None and used + marked > MAX_SECTOR * after:
                continue
            if self.rule and self.groups(t - order.age - 1).budget(j, worth, after, marked, self.rule) < marked:
                continue
            return min(budget, (shares + 0.5) * price)
        return 0.0

    def value(self, t):
        return super().value(t) - self.model_cost

    def long_term(self, bought, sold):
        return long_term(bought, sold)

    def fork(self):
        snapshot = copy(self)
        snapshot.held = {j: copy(p) for j, p in self.held.items()}
        snapshot.tax = copy(self.tax)
        snapshot.tax.carried = [row.copy() for row in self.tax.carried]
        snapshot.year_gains = self.year_gains.copy()
        snapshot.out = Result()
        snapshot.baseline = None
        snapshot.orders = []
        snapshot.last_trade = self.last_trade.copy()
        snapshot.record = snapshot.track_fills = snapshot.record_realizations = False
        return snapshot

    def net_value(self, t):
        # Hypothetical liquidation costs and tax. The live inventory stays open.
        snapshot = self.fork()
        snapshot.liquidate(t)
        return snapshot.out.final_value - self.model_cost

    def advance(self, t, first, week_end):
        self.out.end = day = self.m.dates[t]
        if self.baseline is not None:
            _, baseline = self.baseline
            baseline.advance(t, first, week_end)
        if t == first:
            self.out.start = day
        else:
            self.roll_tax_year(t)
            self.apply_events(t)
            self.fill(t)
            self.pay_tax()
            self.exit_stale(t)
            self.pay_tax()
        total = self.value(t)
        if self.blocked_until is not None and day >= self.blocked_until:
            self.peak, self.blocked_until = total, None
        if week_end and self.blocked_until is None:
            self.peak = max(self.peak, total)
            if total <= self.peak * (1 - BRAKE_FALL):
                self.blocked_until = day + dt.timedelta(days=BRAKE_DAYS)
        self.current = total
        if self.record:
            self.out.daily.append((day, total, self.cash, len(self.held)))
            self.out.holdings.extend((day, self.m.ids[j], x.shares, float(self.m.last[t, j]))
                                     for j, x in self.held.items())

    def prompt(self, t, ranking, enabled):
        nav = self.value(t)
        cols = ranking.order[:30] + sorted(j for j in self.held if j not in ranking.order[:30])
        held = {j: float(p.shares * self.m.last[t, j] / nav) for j, p in self.held.items()}
        labels = {f"Stock {chr(65 + i % 26) * (i // 26 + 1)}": j for i, j in enumerate(cols)}
        candidates = {j for j in ranking.order[:30] if self.m.last[t, j] < PRICE_CAP}
        inputs = stable({
            "cash_weight": self.cash / nav,
            "buying_allowed": enabled,
            "stock_limit": MAX_STOCKS,
            "new_stock_limit": MAX_NEW if self.ever_bought else MAX_STOCKS,
            "stocks": {
                label: {"rank": ranking.rank.get(j), "score": coarse(ranking.score.get(j)),
                        "annual_volatility": coarse(ranking.vol.get(j)), "above_average": ranking.above_sma.get(j),
                        "holding_weight": held.get(j, 0), "within_price_limit": j in candidates}
                for label, j in labels.items()
            },
        })
        return inputs, labels, held, candidates

    def decide_paper(self, t, get_reply=None, proposals=None):
        """get_reply(inputs, labels) -> (stored reply, the labels that reply was asked with)."""
        m, p, day = self.m, self.p, self.m.dates[t]
        ranking = m.rank(t, p)
        total = self.value(t)
        if self.baseline is not None:
            previous, baseline = self.baseline
            self.out.counterfactual.append((m.dates[previous], day, baseline.net_value(t), self.net_value(t)))
        self.tax_payable = self.tax_due > 0
        self.pay_tax()
        allowed = ((self.blocked_until is None or day >= self.blocked_until)
                   and (not p.market_filter or m.index_above(t, p.sma)))
        sells, weights, reasons, notes = {}, {}, {}, []
        if self.manager:
            if proposals is None:
                prompt, labels, held, candidates = self.prompt(t, ranking, allowed)
                reply, labels = get_reply(prompt, {name: self.m.ids[j] for name, j in labels.items()})
                column = {s: j for j, s in enumerate(self.m.ids)}
                labels = {name: column[s] for name, s in labels.items() if s in column}
                actions, invalid = ai.parse(reply["raw"], labels, held, candidates)
                cost = reply["cost"]
                invalid = reply["error"] or invalid
                self.proposals = (actions, invalid, cost)
            else:
                actions, invalid, cost = proposals
            self.model_cost += cost
            total -= cost
            if invalid:
                notes.append(f"Hold: {invalid}")
            else:
                for j, action, weight, reason in actions:
                    reasons[j] = reason
                    if action == "sell" and j in self.held:
                        position = self.held[j]
                        shares = math.floor(position.shares - weight * total / m.last[t, j])
                        if shares > 0:
                            sells[j] = min(shares, position.shares), reason
                    elif (action == "buy" and j not in self.held and j in ranking.order[:30]
                          and m.last[t, j] < PRICE_CAP):
                        weights[j] = weight
            buys = [j for j in ranking.order if j in weights]
        else:
            if not self.pool:
                for j, position in self.held.items():
                    if j not in ranking.rank:
                        reason = "no longer qualifies"
                    elif ranking.rank[j] > p.sell_rank:
                        reason = f"rank {ranking.rank[j]}"
                    elif not ranking.above_sma[j]:
                        reason = f"below {p.sma} day average"
                    else:
                        continue
                    sells[j] = (position.shares, reason)
            extra, buys = self.choose(t, ranking, [j for j in self.held if j not in sells], allowed)
            sells.update({j: (self.held[j].shares, reason) for j, reason in extra.items()})
            if self.pool:
                buys.sort(key=ranking.rank.get)

        if not allowed:
            buys = []
            notes.append("Buying paused by market filter or drawdown brake")

        def sell(j, shares, reason):
            if shares > 0:
                old, why = sells.get(j, (0, ""))
                sells[j] = old + shares, f"{why}; {reason}" if why else reason

        # A sell already outstanding is still an obligation. Never count its shares twice.
        for order in self.orders:
            if order.side == "sell" and order.j in self.held:
                missing = min(order.shares, self.held[order.j].shares) - sells.get(order.j, (0, ""))[0]
                sell(order.j, missing, order.reason)
        prices = m.last[t]
        worth = {j: (pos.shares - sells.get(j, (0, ""))[0]) * prices[j] for j, pos in self.held.items()}
        worth = {j: amount for j, amount in worth.items() if amount > 0}
        ordinary_exits = sum(shares == self.held[j].shares for j, (shares, _) in sells.items())
        if p.trim:
            for j, amount in worth.items():
                if amount > TRIM_ABOVE * total:
                    shares = math.floor((amount - MAX_WEIGHT * total) / prices[j])
                    sell(j, shares, "trim to 10%")
                    worth[j] -= shares * prices[j]

        groups = self.groups(t) if self.rule else None
        largest = None
        if groups or self.record:
            observe = groups or Groups(m, t, 0.40)
            value, members = observe.largest({j: pos.shares * prices[j] for j, pos in self.held.items()})
            largest = {"weight": value / total if total > 0 else 0,
                       "stocks": [m.ids[j] for j in members]}
            if groups and total > 0:
                for j, shares in groups.trims(worth, prices, total, self.rule):
                    sell(j, shares, "together trim to group cap")

        def proceeds():
            size = {j: shares * prices[j] * (1 - costs.SLIPPAGE * self.mult)
                    for j, (shares, _) in sells.items()}
            return sum(value - costs.charges(value, "sell", self.mult)[0] for value in size.values())

        shortfall = self.tax_due - self.cash - proceeds()
        for j in sorted(worth, key=lambda k: (-worth[k], k)):
            if shortfall <= 0:
                break
            shares = min(math.ceil((shortfall + 25 * self.mult) * 1.01 / prices[j]),
                         self.held[j].shares - sells.get(j, (0, ""))[0])
            sell(j, shares, "pay tax")
            worth[j] -= shares * prices[j]
            shortfall = self.tax_due - self.cash - proceeds()
        worth = {j: amount for j, amount in worth.items() if amount > 0}
        available = self.cash - self.tax_due - self.model_cost + proceeds()
        limit = min(MAX_STOCKS - len(worth), MAX_NEW if self.ever_bought else MAX_STOCKS)
        buys = buys[:max(0, limit)]
        vol = {j: ranking.vol.get(j, 0.3) for j in [*worth, *buys]}
        inverse = sum(1 / v for v in vol.values())
        orders = [Order("sell", j, shares=n, reason=reason) for j, (n, reason) in sells.items()]
        for j in buys:
            target = weights[j] if self.manager else (1 / vol[j]) / inverse
            budget = min(MAX_WEIGHT, target) * total
            sector = m.sector[j]
            if sector is not None:
                used = sum(v for k, v in worth.items() if m.sector[k] == sector)
                budget = min(budget, MAX_SECTOR * total - used)
            budget = min(budget, available)
            if groups:
                budget = groups.budget(j, worth, total, budget, self.rule)
            if total <= 0 or budget <= 0 or prices[j] >= PRICE_CAP:
                continue
            price = prices[j] * (1 + costs.SLIPPAGE * self.mult)
            shares = math.floor(budget / price)
            if not shares or (self.rule and shares * price < self.rule.minimum * total):
                continue
            available -= shares * price + costs.charges(shares * price, "buy", self.mult)[0]
            # Reserve full decision budgets for concentration when checking subsequent buys.
            worth[j] = budget
            reason = reasons.get(j, "random" if self.pool else f"rank {ranking.rank[j]}")
            orders.append(Order("buy", j, amount=round(budget, 2), reason=reason))
        self.orders = orders
        self.out.counts[t] = (ordinary_exits, sum(o.side == "buy" for o in orders))
        if self.record:
            self.log_decision(t, ranking, orders)
            self.baseline = t, self.fork()
        return {"orders": [[o.side, m.ids[o.j], o.shares, o.amount, o.reason] for o in orders],
                "notes": notes, "largest": largest,
                "reasons": {m.ids[j]: reason for j, reason in reasons.items()}}
