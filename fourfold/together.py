"""Pairwise, index-residual groups for the frozen v2 limits."""
from dataclasses import dataclass
import math

import numpy as np


@dataclass(frozen=True)
class Together:
    level: float = 0.40
    cap: float = 0.25
    trim_above: float = 0.35
    minimum: float = 0.03


class Groups:
    def __init__(self, market, t, level):
        self.level = level
        self.partners = {}
        key = ("together", t)
        if key not in market._cache:
            quotes = market.total[max(0, t - 126):t + 1]
            index = market.index_price[max(0, t - 126):t + 1]
            if len(quotes) == 127:
                with np.errstate(divide="ignore", invalid="ignore"):
                    residual = quotes[1:] / quotes[:-1] - index[1:, None] / index[:-1, None]
                residual -= residual.mean(axis=0)
                lengths = np.linalg.norm(residual, axis=0)
                valid = (market.history[t] >= 127) & (lengths > 1e-12) & np.isfinite(lengths)
                normalized = np.zeros_like(residual)
                normalized[:, valid] = residual[:, valid] / lengths[valid]
                market._cache[key] = normalized
            else:
                market._cache[key] = np.zeros((0, len(market.ids)))
        self.residual = market._cache[key]

    def group(self, j, holdings):
        for k in holdings:
            if j == k:
                yield k
                continue
            key = (min(j, k), max(j, k))
            if key not in self.partners:
                self.partners[key] = self.residual[:, j] @ self.residual[:, k] >= self.level - 1e-12
            if self.partners[key]:
                yield k

    def largest(self, worth, exclude=frozenset()):
        groups = {tuple(self.group(j, sorted(worth))) for j in worth}
        return max(((sum(worth[j] for j in g), g) for g in groups - exclude),
                   key=lambda pair: (pair[0], tuple(-j for j in pair[1])), default=(0.0, ()))

    def trims(self, worth, prices, total, rule):
        """Reduce the largest violating group first, recomputing overlapping groups."""
        rounded = set()
        while True:
            value, group = self.largest(worth, rounded)
            if value <= rule.trim_above * total:
                return
            fraction = 1 - rule.cap * total / value
            for j in group:
                shares = math.floor(worth[j] * fraction / prices[j])
                if shares:
                    worth[j] -= shares * prices[j]
                    yield j, shares
            # Rounding may leave a tiny portfolio above the threshold.
            rounded.add(group)

    def budget(self, j, worth, total, amount, rule):
        occupied = sum(worth[k] for k in self.group(j, worth))
        room = min(amount, rule.cap * total - occupied)
        return room if room >= rule.minimum * total else 0.0
