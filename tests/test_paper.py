import datetime as dt
import json
import os
import shlex
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from fourfold import ai, config, download, paper, paper_data
from fourfold.engine import Position
from fourfold.forward import PAPER_CASH, PaperPortfolio, long_term
from fourfold.ledger import Ledger, LedgerError
from fourfold.market import Market, Params
from fourfold.together import Groups, Together


def example(end=paper.FIRST_FILL, stocks=20):
    dates = list(pd.bdate_range(end=paper.FIRST, periods=300).date)
    dates += list(pd.bdate_range(start=paper.FIRST_FILL, end=end).date)
    rng = np.random.default_rng(2026)
    drift = np.linspace(.001, .002, stocks)
    close = 100 * np.cumprod(1 + rng.normal(drift, .009, (len(dates), stocks)), axis=0)
    index = 1000 * 1.0003 ** np.arange(len(dates))
    return Market(dates, [f"PRIVATE-{j:02}" for j in range(stocks)], close.copy(), close * 1.02,
                  close * .98, close.copy(), close * 0 + 2e8, close.copy(), close.copy(), {},
                  [(0, set(range(stocks)))], index, ["Sector 1"] * stocks, forward=True)


def test_pairwise_groups_residual_and_no_lookahead():
    m = example(stocks=4)
    t = m.pos[paper.FIRST]
    rng = np.random.default_rng(5)
    x, y = rng.normal(0, .012, (2, 126))
    trend = m.index_price[t - 125:t + 1] / m.index_price[t - 126:t]
    daily = trend[:, None] + np.array([x, x + y, y, x]).T
    m.total[t - 126:t + 1] = np.vstack([np.ones(4), np.cumprod(daily, axis=0)])
    m.history[t, 3] = 126
    g = Groups(m, t, .4)
    assert list(g.group(0, range(4))) == [0, 1]
    assert list(g.group(1, range(4))) == [0, 1, 2]
    assert list(g.group(2, range(4))) == [1, 2]
    assert g.budget(0, {1: 23}, 100, 10, Together()) == 0
    assert g.budget(0, {1: 20}, 100, 10, Together()) == 5
    worth = {0: 160, 1: 160, 2: 80}
    assert list(g.trims(worth, [2, 2, 1, 1], 1000, Together())) == [(0, 30), (1, 30), (2, 30)]
    m.total[-1] *= np.arange(1, 5)
    m.index_price[-1] *= 3
    m._cache.clear()
    assert list(Groups(m, t, .4).group(1, range(4))) == [0, 1, 2]


@pytest.mark.parametrize("raw", [
    '{"actions": [], "actions": []}', '{"actions": [{"stock":"Stock Q","action":"buy","weight":0.1,"reason":"X"}]}',
    '{"actions": [{"stock":"Stock A","action":"buy","weight":NaN,"reason":"X"}]}',
    '{"actions": [{"stock":"Stock A","action":"buy","weight":true,"reason":"X"}]}',
    '{"actions": [{"stock":"Stock A","action":"sell","weight":0.1,"reason":"X"}]}',
    '```json\n{"actions":[]}\n```',
])
def test_ai_invalid_is_hold(raw):
    actions, error = ai.parse(raw, {"Stock A": 1}, {}, {1})
    assert actions == []
    assert error


@pytest.mark.parametrize("tamper", [
    "DROP TRIGGER no_event_update; UPDATE events SET data='{}' WHERE seq=1",
    "DROP TRIGGER no_event_delete; DELETE FROM events WHERE seq=2",
])
def test_ledger_detects_edit_and_truncation(tmp_path, tamper):
    path = tmp_path / "ledger.sqlite"
    with Ledger(path) as ledger:
        ledger.append("decision", "2026-12-31", {"buy": 5})
        ledger.append("session", "2027-01-01", {"fills": 4})
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            ledger.db.execute("UPDATE events SET data='{}'")
        ledger.db.rollback()
        ledger.db.executescript(tamper)
    with pytest.raises(LedgerError, match="integrity failure"):
        Ledger(path)


def test_ai_enforces_limit_at_next_open_and_pending_sale(tmp_path):
    m = example()
    t = m.pos[paper.FIRST]
    rank = m.rank(t, Params()).order
    p = PaperPortfolio(m, Params(), Together(level=.999), manager=True)
    p.ever_bought = True
    p.advance(t, t, False)

    def reply(inputs, labels):
        actions = [{"stock": s, "action": "buy", "weight": 1, "reason": "Strong trend"} for s in inputs["stocks"]]
        return {"raw": json.dumps({"actions": actions}), "error": None, "cost": 0}, labels

    orders = p.decide_paper(t, reply)["orders"]
    assert len(orders) == 3  # All names share a sector capped at 30%.
    assert [order[1] for order in orders] == [m.ids[j] for j in rank[:3]]
    m.open[t + 1, rank[0]] = 25_000
    p.advance(t + 1, t, False)
    assert rank[0] not in p.held
    assert len(p.held) == 2
    assert p.cash >= 0
    assert all(h.shares * m.open[t + 1, j] <= PAPER_CASH * .10 for j, h in p.held.items())


def fake_cli(tmp_path):
    script = tmp_path / "fake model.py"
    script.write_text("""
import json
import os
import sys

inputs = sys.stdin.read()
assert "PRIVATE-" not in inputs and "2026" not in inputs
data = json.loads(inputs)
name = next(iter(data["stocks"]))
result = {"actions": [{"stock": name, "action": "buy", "weight": 1, "reason": "<demo rationale>"}]}
print(json.dumps({"result": json.dumps(result), "total_cost_usd": 0.10}))
""")
    return shlex.join([sys.executable, str(script)])


def test_monthly_workflow_is_idempotent_and_detects_a_rebuilt_fill(tmp_path, monkeypatch):
    m = example()
    calls = []
    original = ai.invoke

    def invoke(prompt, command):
        calls.append(prompt)
        return original(prompt, command)

    monkeypatch.setattr(ai, "invoke", invoke)
    monkeypatch.setenv("FOURFOLD_AI_USD_INR", "85")
    monkeypatch.setattr(config, "MANUAL", tmp_path / "manual")
    monkeypatch.setattr(config, "DATA", tmp_path)
    monkeypatch.setattr(config, "RAW", tmp_path / "raw")
    asked = []
    monkeypatch.setattr(paper_data, "load", lambda *args, **kwargs: asked.append(kwargs["recorded_months"]) or (
        m, pd.DataFrame(columns=["source", "index_name", "date", "close", "div_yield"])))
    downloads, builds = [], []
    monkeypatch.setattr(paper_data, "incremental", downloads.append)
    monkeypatch.setattr(paper_data, "build_current", lambda folder: builds.append(folder) or folder)
    command = fake_cli(tmp_path)
    paper.monthly(tmp_path, paper.FIRST_FILL, command=command)
    path = tmp_path / "paper" / "ledger.sqlite"
    html = (path.parent / "index.html").read_text()
    assert "&lt;demo rationale&gt;" in html and "Momentum 30" in html and "too early" in html
    with Ledger(path) as ledger:
        head = ledger.head
        replies = [reply for (kind, _), reply in ledger.entries.items() if kind == "reply"]
        assert len(replies) == 5 and all(reply["cost"] == 8.5 and not reply["error"] for reply in replies)
        assert paper.V2 in ledger.entries["session", str(paper.FIRST_FILL)]["fills"]
    paper.monthly(tmp_path, paper.FIRST_FILL, command=command)
    with Ledger(path) as ledger:
        assert ledger.head == head
    assert asked == [set(), set()]  # the recorded mid-month start is never treated as a month end
    assert len(calls) == 5 and downloads == [paper.FIRST_FILL] * 2 and len(builds) == 2

    m.open[-1] *= 1.01
    with pytest.raises(LedgerError, match="changed session"):
        paper.monthly(tmp_path, paper.FIRST_FILL, command=command)
    with Ledger(path) as ledger:
        assert ledger.head == head
    assert "Audit stopped" in (path.parent / "index.html").read_text()
    assert len(calls) == 5


def test_waiting_and_replay_no_lookahead_before_first_fill(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "MANUAL", tmp_path / "manual")
    monkeypatch.setattr(config, "DATA", tmp_path)
    paper.monthly(tmp_path, paper.FIRST - dt.timedelta(days=1), offline=True)
    assert "waiting for first decision" in paper.status(tmp_path)
    assert "Waiting for first decision" in (tmp_path / "paper" / "index.html").read_text()
    m = example()
    path = tmp_path / "decisions.sqlite"
    with Ledger(path) as ledger:
        before = example(paper.FIRST)
        paper.replay(before, ledger, demo=True, runs=2)
        orders = ledger.entries["decision", str(paper.FIRST)]
        m.close[-1] *= 2
        m.total[-1] *= 5
        m.adj[-1] *= 7
        m.index_price[-1] *= 10
        paper.replay(m, ledger, demo=True, runs=2)
        assert ledger.entries["decision", str(paper.FIRST)] == orders
        assert len(orders["portfolios"]) == 27
        assert "weekly decisions" in ledger.entries["weekly", str(paper.FIRST)]["portfolios"]


def test_benchmark_price_fallback_and_no_later_yield(tmp_path, monkeypatch):
    d = list(pd.bdate_range("2026-12-29", "2027-01-04").date)
    monkeypatch.setattr(config, "DATA", tmp_path)
    folder = tmp_path / "manual_price" / "NIFTY 200"
    folder.mkdir(parents=True)
    (folder / "2026.csv").write_text(f"Date,Close\n{d[0]:%d/%m/%Y},100\n")
    benchmark = pd.DataFrame({"date": d, "source": "proxy_price_plus_yield", "index_name": "Nifty 200",
                              "close": [22, 101, 102, 103, 104], "div_yield": [np.nan] * 4 + [5]})
    monkeypatch.setattr(config, "RAW", tmp_path / "raw")
    for day, close in zip(d[:-1], [22, 101, 102, 103]):
        path = config.RAW / download.ind_source(day)[1]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"Index Name,Closing Index Value,Div Yield\nNifty 200,{close},1\n")
    np.testing.assert_equal(paper_data.price_index(d), [100, 101, 102, 103, np.nan])
    manual = pd.DataFrame({"date": [d[1], d[-1]], "index_name": "Nifty 200", "tr_close": [200, 211]})
    rows, last = paper_data.total_return(benchmark, "Nifty 200", d, manual)
    assert last == d[-1]
    assert rows[d[2]] == (pytest.approx(200 * 102 / 101), "price + yield proxy")
    assert rows[d[-1]] == (211, "official")


def test_forward_fractional_basis_and_calendar_tax():
    m = example(stocks=1)
    t = m.pos[paper.FIRST_FILL]
    p = PaperPortfolio(m, Params())
    p.held[0] = Position(4, 700, paper.FIRST)
    m.events[t] = {0: (0.75, 0, 200)}
    p.apply_events(t)
    assert p.held[0].shares == 5 and p.held[0].cost == 700 and p.cash == pytest.approx(PAPER_CASH + 50)
    assert not long_term(dt.date(2023, 3, 1), dt.date(2024, 3, 1))
    assert long_term(dt.date(2024, 2, 29), dt.date(2025, 3, 1))


def test_pass_marks_wait_for_36_completed_months_and_preserve_early_fail():
    months = [paper.FIRST, *pd.date_range("2027-01-01", periods=36, freq="ME").date]

    def track(return_):
        t = paper.Track()
        for i, day in enumerate(months):
            value = PAPER_CASH * (1 + i / 36 * return_)
            t.mark(value)
            t.save(day, value, value, True)
        return t

    tracks = {**{name: track(.30) for name in paper.CHANGES}, paper.V2: track(.50), paper.DOUBLE: track(.35),
              **{name: track(.60) for name in paper.AI_NAMES},
              **{f"{name}, doubled costs": track(.45) for name in paper.AI_NAMES}}
    refs = {f: {"track": track(.20), "rows": [(d, 250_000, "official") for d in months],
                "gaps": []} for f in paper.paper_data.FUNDS}
    pools = {name: [track(.4), track(.45)] for name in paper.POOL_NAMES}
    report = {"months": months[:-1], "tracks": tracks, "random": pools}
    assert paper.score(report, refs)["status"] == "too early"
    report["months"] = months
    result = paper.score(report, refs)
    assert result["status"] == result["ai_status"] == "PASS"
    assert result["small_changes_won"] == 15
    tracks[paper.V2].monthly[months[1]]["fall"] = .11
    assert "early drawdown limit" in paper.score(report, refs)["status"]
    refs["Nifty 200 fund"]["rows"][1] = (months[1], 250_000, "price + yield proxy")
    result = paper.score(report, refs)
    assert result["provisional_early_fail"] == [months[1]]
    assert result["status"] == "awaiting official benchmark coverage"


def test_a_latest_day_that_is_also_a_decision_day_is_listed_once(tmp_path):
    from fourfold import site, supabase
    with Ledger(tmp_path / "ledger.sqlite") as ledger:
        book = paper.replay(example(paper.FIRST), ledger, demo=True, runs=2)
        data = site.build(book, {}, paper.FIRST, None)
        rows = supabase.tables(data, ledger)["daily_values"]
    keys = [(r["date"], r["contender"]) for r in rows]
    assert len(keys) == len(set(keys)) and len(data["band"]) == len({row[0] for row in data["band"]})


def test_every_strategy_portfolio_is_published_before_and_after_the_first_fill(tmp_path):
    from fourfold import site
    with Ledger(tmp_path / "ledger.sqlite") as ledger:
        book = paper.replay(example(paper.FIRST), ledger, demo=True, runs=2)
        first = site.build(book, {}, paper.FIRST, None)["portfolios"]
    assert [p["name"] for p in first][:2] == ["rules v2", "rules v1"] and len(first) == 7
    assert sum(p["middle"] for p in first) == 1
    assert first[0]["cash"] == 1 and {r["status"] for r in first[0]["rows"]} == {"to buy"}
    with Ledger(tmp_path / "filled.sqlite") as ledger:
        book = paper.replay(example(), ledger, demo=True, runs=2)
        filled = site.build(book, {}, paper.FIRST_FILL, None)["portfolios"][0]
    assert {r["status"] for r in filled["rows"]} == {"held"} and all(r["shares"] > 0 and r["reason"] for r in filled["rows"])
    assert filled["cash"] + sum(r["weight"] for r in filled["rows"]) == pytest.approx(1)


def test_the_days_before_31_december_do_not_count_as_a_month():
    assert paper.completed([paper.FIRST]) == paper.completed([paper.FIRST, paper.CLOCK]) == 0
    assert paper.completed([paper.FIRST, paper.CLOCK, dt.date(2027, 1, 29)]) == 1


def test_month_end_friday_waits_for_confirmation_before_any_decision(tmp_path):
    jan = dt.date(2027, 1, 29)
    feb = dt.date(2027, 2, 1)
    with Ledger(tmp_path / "ledger.sqlite") as ledger:
        paper.replay(example(jan), ledger, demo=True, runs=2)
        assert ("session", str(jan)) in ledger.entries
        assert ("weekly", str(jan)) not in ledger.entries  # the start was 22 Dec, not this one
        assert ("decision", str(jan)) not in ledger.entries
        paper.replay(example(jan), ledger, demo=True, runs=2, through=feb)
        assert ("decision", str(jan)) in ledger.entries
        paper.replay(example(feb), ledger, demo=True, runs=2)
        assert ("session", str(feb)) in ledger.entries
        assert len([k for k in ledger.entries if k[0] == "prompt"]) == 15  # start, 31 Dec, 29 Jan


def test_stable_ids_survive_a_rename_and_keep_reused_symbols_apart():
    from fourfold import paper_data

    def table(current):
        return pd.DataFrame({"security_id": [current, "ABC"], "symbols": [f"OLD,{current}", "OLD"],
                             "first_date": [dt.date(2010, 1, 1), dt.date(2020, 1, 1)]})

    before, after = paper_data.stable_ids(table("NEW")), paper_data.stable_ids(table("NEWER"))
    assert before["NEW"] == after["NEWER"] == "OLD"
    assert before["ABC"] == "OLD@2020-01-01"


def test_a_correction_is_refused_until_accepted_and_the_original_is_kept():
    with Ledger(":memory:") as ledger:
        paper.check_entry(ledger, "session", "d", {"price": 1})
        with pytest.raises(LedgerError):
            paper.check_entry(ledger, "session", "d", {"price": 2})
        paper.check_entry(ledger, "session", "d", {"price": 2}, accept="NSE corrected the file")
        paper.check_entry(ledger, "session", "d", {"price": 2})
        assert ledger.entries["session", "d"]["price"] == 1
        assert ledger.entries["revision", "session/d/1"]["reason"] == "NSE corrected the file"


def test_sector_survives_the_new_isin_a_split_brings():
    reference = pd.DataFrame({"ISIN Code": ["INE066F01020", "INE002A01018"], "Industry": ["Capital Goods", None]})
    before, after = ["INE066F01012"], ["INE066F01012", "INE066F01020"]
    assert paper_data.sectors(reference, [before, after, ["INE002A01018"]]) == ["Capital Goods", "Capital Goods", None]


def test_weekly_decision_waits_while_the_month_end_is_undetermined():
    friday = dt.date(2023, 12, 29)
    days = [friday - dt.timedelta(days=1), friday]
    assert paper.period_ends(days, 1) == (False, False)
    assert paper.period_ends(days, 1, through=friday) == (False, False)
    assert paper.period_ends(days, 1, through=dt.date(2024, 1, 1)) == (True, True)
    assert paper.period_ends([*days, dt.date(2024, 1, 1)], 1) == (True, True)
    mid_month = dt.date(2023, 12, 15)
    assert paper.period_ends([mid_month], 0) == (False, True)


def test_money_uses_indian_digit_grouping():
    from fourfold.dashboard import money
    cases = {0: "₹0", 999: "₹999", 1000: "₹1,000", 287386: "₹2,87,386", 12345678: "₹1,23,45,678", -5000: "-₹5,000"}
    assert {k: money(k) for k in cases} == cases


def test_every_forward_competitor_starts_with_two_and_a_half_lakh(tmp_path):
    from fourfold.engine import START_CASH
    assert PAPER_CASH == 250_000 and START_CASH == 200_000  # v1 history keeps its own capital
    with Ledger(tmp_path / "ledger.sqlite") as ledger:
        book = paper.replay(example(paper.FIRST), ledger, demo=True, runs=2)
        assert {p.cash for p in book["entries"].values()} == {PAPER_CASH}
        everyone = [*book["tracks"].values(), *(t for ts in book["random"].values() for t in ts)]
        assert {t.latest["value"] for t in everyone} == {PAPER_CASH}
        assert ledger.entries["decision", str(paper.FIRST)]


def fake_openai(monkeypatch, create):
    from types import SimpleNamespace as NS
    monkeypatch.delenv("FOURFOLD_AI_COMMAND", raising=False)
    monkeypatch.setattr(ai.openai, "OpenAI", lambda **kwargs: NS(responses=NS(create=create)))
    ai.require_working_model.cache_clear()


def test_api_call_charges_list_price_and_offers_no_tools(monkeypatch):
    from types import SimpleNamespace as NS
    seen, answer = {}, {"status": "completed", "text": '{"actions":[]}'}

    def create(**request):
        seen.update(request)
        return NS(status=answer["status"], output_text=answer["text"], model=ai.MODEL,
                  usage=NS(input_tokens=2000, output_tokens=500))

    fake_openai(monkeypatch, create)
    raw, usd, error = ai.unwrap(ai.invoke("numbers"))
    assert (raw, error) == ('{"actions":[]}', None) and usd == pytest.approx(0.009)
    assert seen["model"] == ai.MODEL and "tools" not in seen and seen["store"] is False
    for bad in ({"status": "incomplete"}, {"text": ""}):
        answer.update(status="completed", text='{"actions":[]}')
        answer.update(bad)
        assert ai.unwrap(ai.invoke("numbers"))[2]


def test_a_broken_key_stops_before_an_ai_decision_is_sealed(tmp_path, monkeypatch):
    def create(**request):
        raise ai.openai.OpenAIError("bad key")

    fake_openai(monkeypatch, create)
    monkeypatch.setenv("FOURFOLD_AI_USD_INR", "85")
    with Ledger(tmp_path / "ledger.sqlite") as ledger:
        with pytest.raises(RuntimeError, match="cannot answer"):
            ai.request(ledger, "2026-12-31/AI manager 1", {"stocks": {}}, None, False)
        assert not ledger.entries


def test_site_file_ranks_every_contender_by_money(tmp_path):
    from fourfold import site
    with Ledger(tmp_path / "ledger.sqlite") as ledger:
        book = paper.replay(example(dt.date(2026, 12, 31)), ledger, demo=True, runs=2)
    data = site.build(book, {}, dt.date(2026, 12, 31), None)
    assert {c["key"] for c in data["contenders"]} == {"rules", "ai", "v1", "top30", "all"}
    assert [c["net"] for c in data["contenders"]] == sorted((c["net"] for c in data["contenders"]), reverse=True)
    assert data["capital"] == PAPER_CASH and not data["waiting"] and data["run_at"].endswith("+05:30")
    assert [r["name"] for r in data["runs"]] == [f"run {i}" for i in range(1, 6)]
    assert data["luck"][-1][0] == data["as_of"] and all(0 <= x <= 1 for row in data["luck"] for x in row[1:])
    assert data["risk"] == []  # no index fund, nothing to measure against
    assert site.build(None, {}, dt.date(2026, 12, 1), None)["waiting"]


def test_risk_figures_wait_for_history_and_measure_against_the_index():
    from fourfold import site
    days = [str(dt.date(2027, 1, 1) + dt.timedelta(days=i)) for i in range(200)]
    moves = np.random.default_rng(1).normal(0.0005, 0.01, 200)
    index = list(zip(days, 100 * np.cumprod(1 + moves)))
    assert set(site.risk(index[:63], index[:63]).values()) == {None}

    same = site.risk(index, index)
    assert same["beta"] == pytest.approx(1) and same["lead"] == same["low"] == same["high"] == 0

    double = list(zip(days, 100 * np.cumprod(1 + 2 * moves)))
    twice = site.risk(double, index)
    assert twice["beta"] == pytest.approx(2) and twice["volatility"] == pytest.approx(2 * same["volatility"])
    assert twice["low"] < twice["lead"] < twice["high"]


@pytest.mark.skipif(shutil.which("rclone") is None, reason="needs rclone")
def test_seeding_again_leaves_the_cloud_ledger_and_standings_alone(tmp_path):
    data, bucket = tmp_path / "data", tmp_path / "bucket"
    files = ["raw/a", "fourfold/paper/ledger.sqlite", "fourfold/paper/site.json", "fourfold/paper/built-x/c"]
    for name in files:
        (data / name).parent.mkdir(parents=True, exist_ok=True)
        (data / name).write_text("mac")
    env = {**os.environ, "REMOTE": str(bucket), "FOURFOLD_DATA": str(data)}
    seed = [str(Path(__file__).resolve().parents[1] / "scripts" / "cloud.sh"), "seed"]
    subprocess.run(seed, env=env, check=True, capture_output=True)
    assert (bucket / "fourfold/paper/ledger.sqlite").read_text() == "mac"
    assert not (bucket / "fourfold/paper/built-x").exists()

    for name in files[1:3]:
        (bucket / name).write_text("cloud")
    (data / "manual").mkdir()
    (data / "manual/new.csv").write_text("mac")
    subprocess.run(seed, env=env, check=True, capture_output=True)
    assert [(bucket / name).read_text() for name in files[1:3]] == ["cloud", "cloud"]
    assert (bucket / "manual/new.csv").exists()


def test_supabase_copy_holds_the_ledger_and_readable_trades(tmp_path):
    from fourfold import site, supabase
    with Ledger(tmp_path / "ledger.sqlite") as ledger:
        book = paper.replay(example(dt.date(2027, 1, 4)), ledger, demo=True, runs=2)
        data = supabase.tables(site.build(book, {}, dt.date(2027, 1, 4), None), ledger)
    assert [r["seq"] for r in data["ledger_events"]] == list(range(1, ledger.seq + 1))
    assert data["trades"] and {r["portfolio"] for r in data["trades"]} <= set(supabase.PORTFOLIOS.values())
    assert {r["contender"] for r in data["standings"]} >= {"rules v2", "run 5", "random top 30"}
    schema = (Path(__file__).resolve().parents[1] / "supabase" / "schema.sql").read_text()
    for table, rows in data.items():
        columns = schema.split(f"public.fourfold_{table} (")[1].split(");")[0]
        assert all(column in columns for row in rows[:1] for column in row), table


def test_supabase_push_batches_upserts_and_never_sends_a_new_key_as_a_bearer_token():
    from fourfold import supabase
    sent = []

    class Session:
        def post(self, url, json, headers, timeout):
            sent.append((url, len(json), headers))
            return type("Reply", (), {"status_code": 201 if "good" in url else 403, "text": "permission denied"})

    supabase.push("https://x.co/", "sb_secret_abc", {"good": [{}] * 501}, Session())
    assert [(url, n) for url, n, _ in sent] == [("https://x.co/rest/v1/fourfold_good", 500), ("https://x.co/rest/v1/fourfold_good", 1)]
    assert "Authorization" not in sent[0][2] and "merge-duplicates" in sent[0][2]["Prefer"]
    assert supabase.headers("eyJabc")["Authorization"] == "Bearer eyJabc"
    with pytest.raises(RuntimeError, match="403"):
        supabase.push("https://x.co", "sb_secret_abc", {"bad": [{}]}, Session())
