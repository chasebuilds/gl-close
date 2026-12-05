import datetime as dt

from conftest import D, accounts, mini_cfg

from gl_close.entries import generate_entries, mirror
from gl_close.model import Accrual, JournalEntry, JournalLine, Period, Schedule, SubledgerBalance
from gl_close.tieout import (
    check_reversals,
    check_rollforward,
    check_schedules,
    check_subledgers,
    check_tb_balanced,
    run_tieouts,
)

DEC = Period(2026, 12)
ACC = accounts()


def test_tb_balanced_pass_and_fail():
    assert check_tb_balanced({"1000": D(100), "2000": D(-60), "3000": D(-40)}).passed
    bad = check_tb_balanced({"1000": D(100), "2000": D(-60)})
    assert not bad.passed and "40.00" in bad.summary


def test_rollforward_pass_and_fail_ignores_pl():
    opening = {"1000": D(100), "6000": D(999)}
    activity = {"1000": D(25), "6000": D(5)}
    assert check_rollforward(ACC, opening, activity, {"1000": D(125), "6000": D(1)}).passed
    bad = check_rollforward(ACC, opening, activity, {"1000": D(120)})
    assert not bad.passed and "1000 off 5.00" in bad.summary
    assert all(r["account"] != "6000" for r in bad.rows)


def test_subledger_within_and_outside_tolerance():
    gl = {"1200": D("1000.00"), "2000": D("-500.00")}
    ok = [SubledgerBalance(DEC, "AR", ("1200",), D("1000.40")), SubledgerBalance(DEC, "AP", ("2000",), D("500.00"))]
    assert check_subledgers(ACC, gl, ok, DEC, D("1.00")).passed
    bad = [SubledgerBalance(DEC, "AP", ("2000",), D("487.50"))]
    r = check_subledgers(ACC, gl, bad, DEC, D("1.00"))
    assert not r.passed and "AP off -12.50" in r.summary


def test_subledger_other_periods_ignored():
    r = check_subledgers(ACC, {}, [SubledgerBalance(DEC.prev, "AR", ("1200",), D(5))], DEC)
    assert r.passed and "no subledger" in r.summary


def test_subledger_multi_account_net_book_value():
    acc = dict(ACC)
    from gl_close.model import Account
    acc["1500"], acc["1510"] = Account("1500", "FA", "asset", "FA"), Account("1510", "AccDep", "asset", "FA")
    gl = {"1500": D("1000"), "1510": D("-300")}
    assert check_subledgers(acc, gl, [SubledgerBalance(DEC, "FA", ("1500", "1510"), D("700.00"))], DEC).passed


def _accrual(eid, date, amt="100.00"):
    return JournalEntry(eid, date, (JournalLine("6000", debit=D(amt)), JournalLine("2100", credit=D(amt))), "accrual:X")


def test_reversals_complete():
    acc = _accrual("ACR-1", dt.date(2026, 11, 30))
    r = check_reversals([acc, mirror(acc, "REV-1", dt.date(2026, 12, 1), "reversal:X")], DEC)
    assert r.passed and "all 1" in r.summary


def test_reversal_missing():
    r = check_reversals([_accrual("ACR-1", dt.date(2026, 11, 30))], DEC)
    assert not r.passed and "no reversal" in r.summary


def test_reversal_wrong_date():
    acc = _accrual("ACR-1", dt.date(2026, 11, 30))
    r = check_reversals([acc, mirror(acc, "REV-1", dt.date(2026, 12, 2), "reversal:X")], DEC)
    assert not r.passed and "expected 2026-12-01" in r.summary


def test_reversal_not_mirrored():
    acc = _accrual("ACR-1", dt.date(2026, 11, 30))
    wrong = JournalEntry("REV-1", dt.date(2026, 12, 1), (JournalLine("6000", debit=D(90)), JournalLine("2100", credit=D(90))),
                         "reversal:X", reverses="ACR-1")
    r = check_reversals([acc, wrong], DEC)
    assert not r.passed and "mirror" in r.summary


def test_reversal_duplicated():
    acc = _accrual("ACR-1", dt.date(2026, 11, 30))
    revs = [mirror(acc, f"REV-{i}", dt.date(2026, 12, 1), "reversal:X") for i in range(2)]
    assert "2 reversals" in check_reversals([acc, *revs], DEC).summary


def test_reversal_check_only_looks_at_prior_period():
    assert check_reversals([_accrual("ACR-OLD", dt.date(2026, 10, 31))], DEC).passed


def test_schedule_balance_match_and_mismatch():
    s = Schedule("S", "s", "prepaid", D("1200.00"), dt.date(2026, 10, 1), 12, "full_month", "1300", "6500")
    # recognized Oct, Nov, Dec = 300; remaining 900
    assert check_schedules(ACC, {"1300": D("900.00")}, [s], DEC).passed
    r = check_schedules(ACC, {"1300": D("1000.00")}, [s], DEC)
    assert not r.passed and "1300 prepaid off 100.00" in r.summary


def test_deferred_schedule_uses_credit_sign():
    s = Schedule("R", "r", "deferred", D("600.00"), dt.date(2026, 12, 1), 6, "full_month", "2400", "4000")
    assert check_schedules(ACC, {"2400": D("-500.00")}, [s], DEC).passed
    assert not check_schedules(ACC, {"2400": D("500.00")}, [s], DEC).passed


def test_run_tieouts_applies_generated_entries():
    cfg = mini_cfg(
        accruals=[Accrual("A", "a", "fixed", "6000", "2100", amount=D("50.00"))],
        trial_balance={DEC.prev: {"1000": D(100), "3000": D(-100)}, DEC: {"1000": D(100), "3000": D(-100)}},
        activity={DEC: {}},
    )
    run = run_tieouts(cfg, generate_entries(cfg))
    assert run.adjusted_tb["2100"] == D("-50.00")
    by = {r.id: r for r in run.results}
    assert by["tb_balanced"].passed and by["rollforward"].passed


def test_run_tieouts_without_prior_period_fails_rollforward():
    cfg = mini_cfg(trial_balance={DEC: {}})
    by = {r.id: r for r in run_tieouts(cfg, []).results}
    assert not by["rollforward"].passed


def test_demo_tieouts(demo_cfg):
    run = run_tieouts(demo_cfg, generate_entries(demo_cfg))
    result = {r.id: r.passed for r in run.results}
    assert result == {"tb_balanced": True, "rollforward": True, "subledger": False, "reversals": False,
                      "schedules": True, "flux": False}
    sub = next(r for r in run.results if r.id == "subledger")
    assert "AR off -412.50" in sub.summary and "AP" not in sub.summary
