"""Run every part of the close once and keep the results together for the renderers."""

from __future__ import annotations

from dataclasses import dataclass

from .bizcal import BusinessCalendar
from .closeplan import Plan, PlanError, plan_close
from .entries import generate_entries
from .model import CloseConfig, JournalEntry
from .status import Progress, progress
from .tieout import TieoutRun, run_tieouts


@dataclass
class CloseRun:
    cfg: CloseConfig
    entries: list[JournalEntry]
    plan: Plan | None
    plan_issues: list[str]
    tieouts: TieoutRun
    progress: Progress


def run_close(cfg: CloseConfig) -> CloseRun:
    entries = generate_entries(cfg)
    cal = BusinessCalendar(cfg.holidays)
    try:
        plan, issues = plan_close(cfg.tasks, cfg.capacity_hours, cfg.deadline_bd, cal, cfg.period.end), []
    except PlanError as exc:
        plan, issues = None, exc.issues
    return CloseRun(cfg, entries, plan, issues, run_tieouts(cfg, entries), progress(cfg.tasks, cfg.status, plan))
