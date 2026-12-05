"""Close task status tracking and a progress view."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from .closeplan import Plan
from .model import Task

STATUSES = ("not_started", "in_progress", "done", "blocked")
ALIASES = {"not started": "not_started", "todo": "not_started", "": "not_started",
           "in progress": "in_progress", "wip": "in_progress", "complete": "done", "completed": "done"}


def normalize_status(text: str) -> str:
    s = str(text).strip().lower().replace("-", " ")
    s = ALIASES.get(s, s.replace(" ", "_"))
    if s not in STATUSES:
        raise ValueError(f"unknown status {text!r}; use one of {', '.join(STATUSES)}")
    return s


@dataclass
class StatusRow:
    task: Task
    status: str
    note: str
    finish_bd: int | None
    critical: bool
    warnings: list[str] = field(default_factory=list)


@dataclass
class Progress:
    rows: list[StatusRow]
    counts: dict[str, int]
    hours_total: Decimal
    hours_done: Decimal
    unknown_ids: list[str]

    @property
    def pct_hours(self) -> Decimal:
        if self.hours_total == 0:
            return Decimal(0)
        return (self.hours_done / self.hours_total * 100).quantize(Decimal("0.1"))

    @property
    def warnings(self) -> list[str]:
        return [f"{r.task.id}: {w}" for r in self.rows for w in r.warnings]


def progress(tasks: list[Task], status: dict[str, tuple[str, str]], plan: Plan | None = None) -> Progress:
    """status maps task id -> (status, note). Missing tasks count as not started."""
    st = {tid: (normalize_status(s), note) for tid, (s, note) in status.items()}
    planned = plan.by_id() if plan else {}
    rows = []
    for t in tasks:
        s, note = st.get(t.id, ("not_started", ""))
        warn = []
        open_deps = [d for d in t.depends if st.get(d, ("not_started", ""))[0] != "done"]
        if s in ("done", "in_progress") and open_deps:
            warn.append(f"{s.replace('_', ' ')} while dependencies are open: {', '.join(open_deps)}")
        if s == "blocked" and not note.strip():
            warn.append("blocked with no note saying why")
        tp = planned.get(t.id)
        rows.append(StatusRow(t, s, note, tp.finish_bd if tp else None, bool(tp and tp.critical), warn))
    counts = {k: sum(r.status == k for r in rows) for k in STATUSES}
    total = sum((t.hours for t in tasks), Decimal(0))
    done = sum((r.task.hours for r in rows if r.status == "done"), Decimal(0))
    known = {t.id for t in tasks}
    return Progress(rows, counts, total, done, sorted(set(st) - known))
