"""Close calendar: critical path method over the task list, mapped onto close business days.

Time is measured in working hours from the start of BD1. A day holds `capacity` hours, so
hour h falls on business day floor(h / capacity) + 1. Tasks start as early as their
dependencies allow (no resource leveling); owner overload is reported, not fixed.
"""

from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass, field
from decimal import Decimal

from .bizcal import BusinessCalendar
from .model import Task


class PlanError(ValueError):
    def __init__(self, issues: list[str]) -> None:
        super().__init__("; ".join(issues))
        self.issues = issues


def find_cycle(tasks: list[Task]) -> list[str] | None:
    """One dependency cycle as [a, b, ..., a], or None. Unknown dependencies are ignored here."""
    deps = {t.id: [d for d in t.depends] for t in tasks}
    state: dict[str, int] = {}  # 1 = on stack, 2 = done
    stack: list[str] = []

    def visit(n: str) -> list[str] | None:
        state[n] = 1
        stack.append(n)
        for d in deps.get(n, []):
            if d not in deps:
                continue
            if state.get(d) == 1:
                return stack[stack.index(d):] + [d]
            if d not in state and (cyc := visit(d)):
                return cyc
        stack.pop()
        state[n] = 2
        return None

    for t in tasks:
        if t.id not in state and (cyc := visit(t.id)):
            return list(reversed(cyc))
    return None


def validate(tasks: list[Task]) -> list[str]:
    issues = []
    seen: set[str] = set()
    for t in tasks:
        if t.id in seen:
            issues.append(f"duplicate task id {t.id}")
        seen.add(t.id)
        if t.hours < 0:
            issues.append(f"task {t.id} has negative hours")
    for t in tasks:
        for d in t.depends:
            if d == t.id:
                issues.append(f"task {t.id} depends on itself")
            elif d not in seen:
                issues.append(f"task {t.id} depends on missing task {d}")
    cyc = find_cycle(tasks)
    if cyc and len(cyc) > 2:
        issues.append("dependency cycle: " + " -> ".join(cyc))
    return issues


def topo_order(tasks: list[Task]) -> list[str]:
    """Kahn's algorithm; ties keep input order so output is deterministic."""
    issues = validate(tasks)
    if issues:
        raise PlanError(issues)
    pos = {t.id: i for i, t in enumerate(tasks)}
    indeg = {t.id: len(set(t.depends)) for t in tasks}
    succ: dict[str, list[str]] = {t.id: [] for t in tasks}
    for t in tasks:
        for d in set(t.depends):
            succ[d].append(t.id)
    ready = sorted((i for i, n in indeg.items() if n == 0), key=pos.get)
    out = []
    while ready:
        n = ready.pop(0)
        out.append(n)
        for s in succ[n]:
            indeg[s] -= 1
            if indeg[s] == 0:
                ready.append(s)
                ready.sort(key=pos.get)
    return out


@dataclass
class TaskPlan:
    task: Task
    es: Decimal
    ef: Decimal
    ls: Decimal = Decimal(0)
    lf: Decimal = Decimal(0)
    start_bd: int = 1
    finish_bd: int = 1
    start_date: dt.date | None = None
    finish_date: dt.date | None = None
    late_deadline: bool = False
    late_due: bool = False

    @property
    def slack(self) -> Decimal:
        return self.ls - self.es

    @property
    def critical(self) -> bool:
        return self.slack == 0


@dataclass
class Overload:
    owner: str
    bd: int
    date: dt.date
    hours: Decimal
    tasks: list[str]


@dataclass
class Plan:
    tasks: list[TaskPlan]
    critical_path: list[str]
    length_hours: Decimal
    length_bd: int
    capacity: Decimal
    deadline_bd: int
    deadline_date: dt.date
    overloads: list[Overload] = field(default_factory=list)

    def by_id(self) -> dict[str, TaskPlan]:
        return {tp.task.id: tp for tp in self.tasks}

    @property
    def late(self) -> list[TaskPlan]:
        return [tp for tp in self.tasks if tp.late_deadline or tp.late_due]


def hour_to_bd(h: Decimal, capacity: Decimal, finish: bool) -> int:
    """Business day holding working hour h. A finish at exactly 8.0 is still BD1."""
    if finish:
        return max(1, math.ceil(h / capacity))
    return math.floor(h / capacity) + 1


def plan_close(
    tasks: list[Task],
    capacity: Decimal = Decimal(8),
    deadline_bd: int = 5,
    cal: BusinessCalendar | None = None,
    period_end: dt.date | None = None,
) -> Plan:
    if capacity <= 0:
        raise ValueError("capacity must be positive")
    cal = cal or BusinessCalendar()
    period_end = period_end or dt.date.today()
    order = topo_order(tasks)
    byid = {t.id: t for t in tasks}
    plans: dict[str, TaskPlan] = {}
    for n in order:
        t = byid[n]
        es = max((plans[d].ef for d in t.depends), default=Decimal(0))
        plans[n] = TaskPlan(t, es, es + t.hours)
    end = max((p.ef for p in plans.values()), default=Decimal(0))
    succ: dict[str, list[str]] = {n: [] for n in order}
    for t in tasks:
        for d in set(t.depends):
            succ[d].append(t.id)
    for n in reversed(order):
        p = plans[n]
        p.lf = min((plans[s].ls for s in succ[n]), default=end)
        p.ls = p.lf - p.task.hours
    for p in plans.values():
        p.finish_bd = hour_to_bd(p.ef, capacity, finish=True)
        p.start_bd = hour_to_bd(p.es, capacity, finish=False) if p.task.hours > 0 else p.finish_bd
        p.start_date = cal.bd(period_end, p.start_bd)
        p.finish_date = cal.bd(period_end, p.finish_bd)
        p.late_deadline = p.finish_bd > deadline_bd
        p.late_due = p.task.due_bd is not None and p.finish_bd > p.task.due_bd

    path: list[str] = []
    starts = [n for n in order if plans[n].critical and plans[n].es == 0]
    if starts:
        cur = starts[0]
        path.append(cur)
        while plans[cur].ef < end:
            nxt = [s for s in succ[cur] if plans[s].critical and plans[s].es == plans[cur].ef]
            nxt.sort(key=order.index)
            cur = nxt[0]
            path.append(cur)

    load: dict[tuple[str, int], tuple[Decimal, list[str]]] = {}
    for p in plans.values():
        if p.task.hours <= 0:
            continue
        for k in range(hour_to_bd(p.es, capacity, False), hour_to_bd(p.ef, capacity, True) + 1):
            lo, hi = max(p.es, (k - 1) * capacity), min(p.ef, k * capacity)
            if hi > lo:
                h, ids = load.get((p.task.owner, k), (Decimal(0), []))
                load[(p.task.owner, k)] = (h + hi - lo, ids + [p.task.id])
    overloads = [Overload(o, k, cal.bd(period_end, k), h, ids)
                 for (o, k), (h, ids) in sorted(load.items()) if h > capacity]

    return Plan(
        tasks=[plans[n] for n in order],
        critical_path=path,
        length_hours=end,
        length_bd=hour_to_bd(end, capacity, finish=True) if end > 0 else 0,
        capacity=capacity,
        deadline_bd=deadline_bd,
        deadline_date=cal.bd(period_end, deadline_bd),
        overloads=overloads,
    )
