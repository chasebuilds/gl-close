import datetime as dt
import random
from collections import Counter
from decimal import Decimal

import pytest
from conftest import D, mini_cfg

from gl_close.entries import (
    accrual_amount,
    add_months,
    apply_entries,
    generate_entries,
    je_rows,
    remaining_after,
    schedule_lines,
    summarize,
)
from gl_close.model import Accrual, Period, Receipt, Schedule

DEC = Period(2026, 12)


def sched(amount, start, months, conv, kind="prepaid", id="S"):
    bal, pl = ("1300", "6500") if kind == "prepaid" else ("2400", "4000")
    return Schedule(id, f"sched {id}", kind, D(amount), start, months, conv, bal, pl)


def test_add_months_clamps_short_month():
    assert add_months(dt.date(2026, 1, 31), 1) == dt.date(2026, 2, 28)
    assert add_months(dt.date(2028, 1, 31), 1) == dt.date(2028, 2, 29)
    assert add_months(dt.date(2026, 11, 15), 3) == dt.date(2027, 2, 15)


def test_full_month_convention_equal_slices_residue_last():
    lines = schedule_lines(sched("1000.00", dt.date(2026, 11, 20), 3, "full_month"))
    assert [str(p) for p, _ in lines] == ["2026-11", "2026-12", "2027-01"]
    assert [a for _, a in lines] == [D("333.33"), D("333.33"), D("333.34")]


def test_full_month_ignores_start_day():
    a = schedule_lines(sched("1200.00", dt.date(2026, 3, 1), 12, "full_month"))
    b = schedule_lines(sched("1200.00", dt.date(2026, 3, 28), 12, "full_month"))
    assert a == b and all(x == D("100.00") for _, x in a)


def test_daily_convention_hand_computed_partial_months():
    # 2026-12-10 for 3 months, end 2027-03-10 exclusive: Dec 22 + Jan 31 + Feb 28 + Mar 9 = 90 days
    lines = dict(schedule_lines(sched("3250.00", dt.date(2026, 12, 10), 3, "daily")))
    assert lines[Period(2026, 12)] == D("794.44")   # 3250 * 22 / 90 = 794.444
    assert lines[Period(2027, 1)] == D("1119.44")   # 3250 * 31 / 90 = 1119.444
    assert lines[Period(2027, 2)] == D("1011.11")   # 3250 * 28 / 90 = 1011.111
    assert lines[Period(2027, 3)] == D("325.01")    # residue: nominal 325.00
    assert sum(lines.values()) == D("3250.00")


def test_daily_insurance_365_days():
    lines = dict(schedule_lines(sched("14400.00", dt.date(2026, 7, 15), 12, "daily")))
    assert len(lines) == 13  # partial July 2026 through partial July 2027
    assert lines[Period(2026, 7)] == D("670.68")    # 14400 * 17 / 365
    assert lines[Period(2026, 8)] == D("1223.01")   # 14400 * 31 / 365
    assert lines[Period(2026, 11)] == D("1183.56")  # 14400 * 30 / 365
    assert sum(lines.values()) == D("14400.00")


def test_daily_starting_on_first_has_no_partial():
    lines = schedule_lines(sched("3100.00", dt.date(2027, 1, 1), 1, "daily"))
    assert lines == [(Period(2027, 1), D("3100.00"))]


def test_schedule_property_totals_exact_and_remaining_reaches_zero():
    rng = random.Random(42)
    for i in range(300):
        s = sched(Decimal(rng.randint(1, 5_000_000)) / 100, dt.date(2025, rng.randint(1, 12), rng.randint(1, 28)),
                  rng.randint(1, 36), rng.choice(["daily", "full_month"]), id=str(i))
        lines = schedule_lines(s)
        assert sum(a for _, a in lines) == s.amount
        assert all(a >= 0 for _, a in lines)
        assert remaining_after(s, lines[-1][0]) == 0
        assert remaining_after(s, lines[0][0].prev) == s.amount


def test_schedule_validation():
    with pytest.raises(ValueError):
        sched("100", dt.date(2026, 1, 1), 0, "daily")
    with pytest.raises(ValueError):
        sched("100", dt.date(2026, 1, 1), 3, "half_month")
    with pytest.raises(ValueError):
        sched("-1", dt.date(2026, 1, 1), 3, "daily")


def test_accrual_methods():
    fixed = Accrual("F", "f", "fixed", "6000", "2100", amount=D("4500.00"))
    run = Accrual("R", "r", "run_rate", "6000", "2100", history=tuple(D(x) for x in ["1", "2264.15", "2391.72", "2455.06"]))
    po = Accrual("P", "p", "po", "6000", "2100")
    receipts = [Receipt("1", "v", "P", DEC, D("6400"), D("4000")), Receipt("2", "v", "P", DEC, D("1250.50"), D("0")),
                Receipt("3", "v", "P", DEC, D("900"), D("1100")), Receipt("4", "v", "P", DEC.prev, D("500"), D("0"))]
    assert accrual_amount(fixed, DEC, []) == D("4500.00")
    assert accrual_amount(run, DEC, []) == D("2370.31")  # (2264.15 + 2391.72 + 2455.06) / 3
    assert accrual_amount(po, DEC, receipts) == D("3650.50")  # over-invoiced line and prior period ignored


def test_accrual_validation():
    with pytest.raises(ValueError):
        Accrual("X", "x", "guess", "6000", "2100")
    with pytest.raises(ValueError):
        Accrual("X", "x", "fixed", "6000", "2100")
    with pytest.raises(ValueError):
        Accrual("X", "x", "run_rate", "6000", "2100", history=(D(1),), periods=3)


def test_reversals_mirror_accruals_on_day_one():
    cfg = mini_cfg(accruals=[Accrual("A", "a", "fixed", "6000", "2100", amount=D("100.00"))])
    acc, rev = generate_entries(cfg)
    assert acc.date == dt.date(2026, 12, 31) and rev.date == dt.date(2027, 1, 1)
    assert rev.reverses == acc.entry_id and rev.kind == "reversal"
    assert Counter((ln.account, ln.debit, ln.credit) for ln in rev.lines) == \
        Counter((ln.account, ln.credit, ln.debit) for ln in acc.lines)


def test_zero_accrual_skipped():
    cfg = mini_cfg(accruals=[Accrual("P", "p", "po", "6000", "2100")])
    assert generate_entries(cfg) == []


def test_unknown_account_rejected():
    cfg = mini_cfg(accruals=[Accrual("A", "a", "fixed", "9999", "2100", amount=D("1"))])
    with pytest.raises(ValueError, match="9999"):
        generate_entries(cfg)


def test_property_every_generated_entry_balances():
    rng = random.Random(7)
    for _ in range(150):
        accruals = [Accrual(f"A{i}", "a", "fixed", "6000", "2100", amount=Decimal(rng.randint(1, 10**8)) / 100)
                    for i in range(rng.randint(0, 5))]
        schedules = [sched(Decimal(rng.randint(1, 10**8)) / 100, dt.date(2026, rng.randint(1, 12), rng.randint(1, 28)),
                           rng.randint(1, 24), rng.choice(["daily", "full_month"]), rng.choice(["prepaid", "deferred"]),
                           id=f"S{i}") for i in range(rng.randint(0, 6))]
        entries = generate_entries(mini_cfg(accruals=accruals, schedules=schedules))
        for je in entries:
            assert je.balanced and je.total_debit > 0
            assert sum(ln.net for ln in je.lines) == 0
        assert len({je.entry_id for je in entries}) == len(entries)


def test_demo_entries(demo_cfg):
    entries = generate_entries(demo_cfg)
    kinds = {s["kind"]: s["entries"] for s in summarize(entries)}
    assert kinds == {"accrual": 4, "reversal": 4, "prepaid": 3, "deferred": 2}
    assert all(je.balanced for je in entries)
    rows = je_rows(entries)
    assert set(rows[0]) == {"entry_id", "date", "account", "debit", "credit", "memo", "source_rule", "reverses"}


def test_apply_entries_only_in_period():
    cfg = mini_cfg(accruals=[Accrual("A", "a", "fixed", "6000", "2100", amount=D("50.00"))])
    out = apply_entries({"6000": D("10")}, generate_entries(cfg), DEC)
    assert out == {"6000": D("60.00"), "2100": D("-50.00")}  # reversal is dated in January, so not applied
