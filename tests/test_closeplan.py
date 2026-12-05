import datetime as dt

import pytest
from conftest import DEC31, D, T

from gl_close.bizcal import BusinessCalendar
from gl_close.closeplan import PlanError, find_cycle, hour_to_bd, plan_close, topo_order, validate

CAL = BusinessCalendar([dt.date(2027, 1, 1)])


def diamond():
    return [T("A", 2), T("B", 3, ["A"]), T("C", 5, ["A"]), T("D", 1, ["B", "C"])]


def test_diamond_forward_backward_pass():
    p = plan_close(diamond(), D(8), 5, CAL, DEC31).by_id()
    assert (p["A"].es, p["A"].ef) == (0, 2)
    assert (p["B"].es, p["B"].ef, p["B"].ls, p["B"].slack) == (2, 5, 4, 2)
    assert (p["C"].es, p["C"].ef, p["C"].slack) == (2, 7, 0)
    assert (p["D"].es, p["D"].ef) == (7, 8)
    assert [k for k, v in p.items() if v.critical] == ["A", "C", "D"]


def test_diamond_critical_path_and_length():
    plan = plan_close(diamond(), D(8), 5, CAL, DEC31)
    assert plan.critical_path == ["A", "C", "D"]
    assert plan.length_hours == 8 and plan.length_bd == 1  # finishing exactly at hour 8 is still BD1


def test_two_parallel_chains_picks_longest():
    tasks = [T("a1", 4), T("a2", 4, ["a1"]), T("b1", 3), T("b2", 3, ["b1"]), T("b3", 3, ["b2"]), T("end", 1, ["a2", "b3"])]
    plan = plan_close(tasks, D(8), 5, CAL, DEC31)
    assert plan.critical_path == ["b1", "b2", "b3", "end"]
    assert plan.by_id()["a2"].slack == 1


def test_bd_mapping_and_dates_cross_holiday():
    plan = plan_close([T("x", 6), T("y", 6, ["x"])], D(8), 5, CAL, DEC31)
    y = plan.by_id()["y"]
    assert (y.start_bd, y.finish_bd) == (1, 2)
    assert y.start_date == dt.date(2027, 1, 4) and y.finish_date == dt.date(2027, 1, 5)


@pytest.mark.parametrize("h, finish, want", [
    (0, False, 1), (8, False, 2), (7.5, False, 1), (8, True, 1), (8.5, True, 2), (0, True, 1),
])
def test_hour_to_bd(h, finish, want):
    assert hour_to_bd(D(h), D(8), finish) == want


def test_late_against_deadline_and_due():
    plan = plan_close([T("a", 30, due=5), T("b", 12, ["a"], due=5)], D(8), 5, CAL, DEC31)
    b = plan.by_id()["b"]
    assert b.finish_bd == 6 and b.late_deadline and b.late_due
    assert [tp.task.id for tp in plan.late] == ["b"]
    assert plan.deadline_date == dt.date(2027, 1, 8)


def test_due_bd_earlier_than_deadline():
    a = plan_close([T("a", 10, due=1)], D(8), 5, CAL, DEC31).by_id()["a"]
    assert a.late_due and not a.late_deadline


def test_owner_overload_detected():
    tasks = [T("a", 6, owner="Pat"), T("b", 3, owner="Pat"), T("c", 8, owner="Sam")]
    plan = plan_close(tasks, D(8), 5, CAL, DEC31)
    assert len(plan.overloads) == 1
    o = plan.overloads[0]
    assert (o.owner, o.bd, o.hours, o.tasks) == ("Pat", 1, 9, ["a", "b"])


def test_overload_splits_hours_across_days():
    tasks = [T("a", 4, owner="Pat"), T("b", 10, ["a"], owner="Pat"), T("c", 8, owner="Pat")]
    loads = {o.bd: o.hours for o in plan_close(tasks, D(8), 5, CAL, DEC31).overloads}
    assert loads == {1: 16}  # day 1: a 4 + b 4 + c 8; day 2: b 6 only


def test_zero_hour_milestone():
    plan = plan_close([T("a", 8), T("m", 0, ["a"])], D(8), 5, CAL, DEC31)
    m = plan.by_id()["m"]
    assert m.start_bd == m.finish_bd == 1 and m.critical


def test_cycle_detected_and_reported():
    tasks = [T("a", 1, ["c"]), T("b", 1, ["a"]), T("c", 1, ["b"]), T("d", 1)]
    cyc = find_cycle(tasks)
    assert cyc[0] == cyc[-1] and set(cyc) == {"a", "b", "c"}
    with pytest.raises(PlanError, match="cycle"):
        plan_close(tasks, D(8), 5, CAL, DEC31)


def test_cycle_order_reads_as_precedence():
    cyc = find_cycle([T("a", 1, ["b"]), T("b", 1, ["a"])])
    assert cyc in (["a", "b", "a"], ["b", "a", "b"])


def test_missing_self_and_duplicate_dependencies():
    issues = validate([T("a", 1, ["zz"]), T("b", 1, ["b"]), T("a", 2)])
    assert any("missing task zz" in i for i in issues)
    assert any("depends on itself" in i for i in issues)
    assert any("duplicate task id a" in i for i in issues)


def test_no_cycle_returns_none():
    assert find_cycle(diamond()) is None
    assert validate(diamond()) == []


def test_topo_order_deterministic():
    tasks = [T("z", 1), T("y", 1), T("x", 1, ["z", "y"]), T("w", 1, ["z"])]
    assert topo_order(tasks) == ["z", "y", "x", "w"]  # ties keep input order


def test_capacity_must_be_positive():
    with pytest.raises(ValueError):
        plan_close(diamond(), D(0), 5, CAL, DEC31)


def test_demo_plan(demo_cfg):
    plan = plan_close(demo_cfg.tasks, demo_cfg.capacity_hours, demo_cfg.deadline_bd,
                      BusinessCalendar(demo_cfg.holidays), demo_cfg.period.end)
    assert plan.critical_path == ["T01", "T05", "T10", "T11", "T12", "T13", "T14"]
    assert plan.length_hours == 41 and plan.length_bd == 6
    assert [tp.task.id for tp in plan.late] == ["T14"]
    assert {(o.owner, o.bd) for o in plan.overloads} == {("Marco", 1), ("Priya", 1)}
