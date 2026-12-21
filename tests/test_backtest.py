import datetime as dt

import numpy as np
import pandas as pd
import pytest

from fourfold import costs, engine
from fourfold.market import Market, Params

N, STOCKS = 700, 30


def make_market(seed=1, splits=(), dividends=(), prices=None):
    """Random walks. splits: (t, j) halves the price; dividends: (t, j, rupees per share)."""
    rng = np.random.default_rng(seed)
    dates = [d.date() for d in pd.bdate_range("2018-01-01", periods=N)]
    drift = np.linspace(-0.001, 0.002, STOCKS)
    close = prices if prices is not None else 500 * np.exp(np.cumsum(rng.normal(drift, 0.02, (N, STOCKS)), axis=0))
    close = close.copy()
    adj = close.copy()
    events: dict = {}
    for t, j in splits:
        close[t:, j] /= 2
        adj[:t, j] /= 2
        events.setdefault(t, {})[j] = (0.5, 0.0, float(close[t - 1, j]))
    for t, j, amount in dividends:
        events.setdefault(t, {})[j] = (1.0, amount, float(close[t - 1, j]))
    return Market(dates=dates, ids=[f"S{j}" for j in range(STOCKS)], open=close.copy(), high=close * 1.01,
                  low=close * 0.99, close=close.copy(), value=np.full((N, STOCKS), 1e9), adj=adj, total=adj.copy(),
                  events=events, members=[(0, set(range(STOCKS)))], index_price=np.linspace(100, 200, N),
                  sector=[f"sector{j % 6}" for j in range(STOCKS)])


def simulate(m, params=Params(), **kw):
    return engine.Portfolio(m, params, **kw).run(300, N - 1)


def test_charges_match_a_hand_calculation():
    assert costs.charges(20_000, "buy")[0] == pytest.approx(20 + 20 + 0.614 + 0.04 + 3 + 0.18 * 20.654)
    assert costs.charges(20_000, "sell")[0] == pytest.approx(20 + 20 + 0.614 + 0.04 + 20 + 0.18 * 40.654)
    assert costs.charges(1_000, "buy")[0] == pytest.approx(5 + 1 + 0.0307 + 0.002 + 0.15 + 0.18 * 5.0327)
    assert costs.charges(20_000, "buy", 2)[0] == pytest.approx(2 * costs.charges(20_000, "buy")[0])


def test_gains_tax_set_off_exemption_and_carry_forward():
    tax = costs.GainsTax()
    tax.add(100_000, False)
    assert tax.close_year(2020) == pytest.approx(20_800)
    tax.add(225_000, True)
    assert tax.close_year(2021) == pytest.approx(13_000)
    tax.add(-50_000, True)
    tax.add(100_000, False)
    assert tax.close_year(2022) == pytest.approx(20_800)    # a long term loss cannot offset short term
    tax.add(-30_000, False)
    assert tax.close_year(2023) == 0
    tax.add(50_000, False)
    assert tax.close_year(2024) == pytest.approx(20_000 * 0.2 * 1.04)


def test_every_rupee_is_accounted_for_and_limits_hold():
    m = make_market(splits=[(400, 29), (450, 28)], dividends=[(420, 29, 5.0), (500, 27, 3.0)])
    out = simulate(m)
    total = sum(v["pnl"] + v["dividends"] - v["charges"] - v["tax"] for v in out.attribution.values())
    assert total == pytest.approx(out.final_value - engine.START_CASH, abs=0.01)
    assert out.trades and max(row[3] for row in out.daily) <= engine.MAX_STOCKS
    buys = pd.DataFrame(out.trades, columns=["date", "id", "side", "shares", "price", "fee", "reason"])
    buys = buys[buys.side == "buy"]
    per_day = buys.groupby("date").size()
    assert (per_day.iloc[1:] <= engine.MAX_NEW).all()
    values = {row[0]: row[1] for row in out.daily}
    assert all(r.shares * r.price <= 0.11 * values[r.date] for r in buys.itertuples())


def test_split_does_not_change_value():
    flat = np.full((N, STOCKS), 500.0) * np.linspace(1, 2, N)[:, None] * (1 + 0.001 * np.arange(STOCKS))
    plain = simulate(make_market(prices=flat))
    split = simulate(make_market(prices=flat, splits=[(450, j) for j in range(STOCKS)]))
    at = 451 - 300
    assert split.daily[at][1] == pytest.approx(plain.daily[at][1], rel=1e-3)


def test_ranking_never_uses_later_data():
    a, b = make_market(), make_market()
    b.close[501:] *= 3
    b.adj[501:] /= 7
    b.total[501:] *= 0.1
    b.value[501:] = 0
    b.__post_init__()
    x, y = a.rank(500, Params()), b.rank(500, Params())
    assert x.order == y.order and x.score == y.score and x.above_sma == y.above_sma


def test_locked_upper_circuit_delays_a_buy():
    m = make_market()
    first = simulate(m).trades[0]
    t, j = m.pos[first[0]], m.ids.index(first[1])
    locked = make_market()
    price = locked.close[t - 1, j] * 1.05
    locked.open[t, j] = locked.high[t, j] = locked.low[t, j] = price
    later = [x for x in simulate(locked).trades if x[1] == first[1] and x[2] == "buy"]
    assert later[0][0] == m.dates[t + 1]


def test_a_stock_that_stops_trading_is_sold_at_a_discount():
    m = make_market()
    first = simulate(m).trades[0]
    j, t = m.ids.index(first[1]), m.pos[first[0]]
    dead = make_market()
    for a in (dead.open, dead.close, dead.high, dead.low):
        a[t + 3:, j] = np.nan
    dead.__post_init__()
    out = simulate(dead)
    day, sid, price = out.stale_exits[0]
    assert sid == first[1] and price == pytest.approx(0.8 * dead.close[t + 2, j])
    assert dead.pos[day] == t + 2 + engine.STALE_SESSIONS


def test_random_runs_copy_trade_counts_and_are_repeatable():
    m = make_market()
    rules = engine.Portfolio(m, Params())
    counts = rules.run(300, N - 1).counts
    runs = [engine.Portfolio(m, Params(), pool="all", counts=counts, seed=s).run(300, N - 1) for s in (1, 1, 2)]
    assert runs[0].final_value == runs[1].final_value != runs[2].final_value
    assert all(runs[0].counts[t][1] <= counts[t][1] for t in counts)
