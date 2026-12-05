"""Tie-out checks. Each returns a CheckResult with pass/fail, a one-line summary and detail rows."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal

from .entries import apply_entries, remaining_after
from .flux import FluxItem, flux
from .model import Account, CloseConfig, JournalEntry, Period, Schedule, SubledgerBalance
from .money import ZERO, fmt


@dataclass
class CheckResult:
    id: str
    name: str
    passed: bool
    summary: str
    rows: list[dict[str, object]] = field(default_factory=list)


def check_tb_balanced(tb: dict[str, Decimal], label: str = "") -> CheckResult:
    debits = sum((v for v in tb.values() if v > 0), ZERO)
    credits = -sum((v for v in tb.values() if v < 0), ZERO)
    diff = debits - credits
    ok = diff == 0
    return CheckResult("tb_balanced", "Trial balance balances", ok,
                       f"{label}debits {fmt(debits)} vs credits {fmt(credits)}, difference {fmt(diff)}",
                       [{"debits": debits, "credits": credits, "difference": diff, "ok": ok}])


def check_rollforward(accounts: dict[str, Account], opening: dict[str, Decimal], activity: dict[str, Decimal],
                      closing: dict[str, Decimal], tolerance: Decimal = ZERO) -> CheckResult:
    rows = []
    for num in sorted(accounts):
        if not accounts[num].balance_sheet:
            continue
        o, a, c = opening.get(num, ZERO), activity.get(num, ZERO), closing.get(num, ZERO)
        diff = o + a - c
        rows.append({"account": num, "name": accounts[num].name, "opening": o, "activity": a,
                     "closing": c, "difference": diff, "ok": abs(diff) <= tolerance})
    bad = [r for r in rows if not r["ok"]]
    summary = (f"all {len(rows)} balance sheet accounts roll forward" if not bad else
               f"{len(bad)} of {len(rows)} accounts do not roll forward: "
               + ", ".join(f"{r['account']} off {fmt(r['difference'])}" for r in bad))
    return CheckResult("rollforward", "Balance sheet roll-forward", not bad, summary, rows)


def check_subledgers(accounts: dict[str, Account], gl: dict[str, Decimal], subledgers: list[SubledgerBalance],
                     period: Period, tolerance: Decimal = Decimal("1.00")) -> CheckResult:
    rows = []
    for s in (s for s in subledgers if s.period == period):
        first = accounts.get(s.accounts[0])
        if first is None:
            raise ValueError(f"subledger {s.control} maps to unknown account {s.accounts[0]}")
        gl_val = first.natural(sum((gl.get(a, ZERO) for a in s.accounts), ZERO))
        diff = s.balance - gl_val
        rows.append({"control": s.control, "accounts": ";".join(s.accounts), "subledger": s.balance,
                     "gl": gl_val, "difference": diff, "tolerance": tolerance, "ok": abs(diff) <= tolerance})
    bad = [r for r in rows if not r["ok"]]
    if not rows:
        return CheckResult("subledger", "Subledger to GL control accounts", True, "no subledger balances for this period")
    summary = (f"{len(rows)} control accounts tie within {fmt(tolerance)}" if not bad else
               ", ".join(f"{r['control']} off {fmt(r['difference'])}" for r in bad)
               + f" (tolerance {fmt(tolerance)})")
    return CheckResult("subledger", "Subledger to GL control accounts", not bad, summary, rows)


def _sig(je: JournalEntry, swap: bool) -> Counter:
    return Counter((ln.account, ln.credit, ln.debit) if swap else (ln.account, ln.debit, ln.credit) for ln in je.lines)


def check_reversals(journal: list[JournalEntry], period: Period) -> CheckResult:
    """Every accrual dated in the prior period has a mirrored reversal dated day 1 of this period."""
    prior = period.prev
    accruals = [je for je in journal if je.kind == "accrual" and je.date in prior]
    by_target: dict[str, list[JournalEntry]] = {}
    for je in journal:
        if je.reverses:
            by_target.setdefault(je.reverses, []).append(je)
    rows = []
    for acc in accruals:
        revs = by_target.get(acc.entry_id, [])
        if not revs:
            problem = "no reversal"
        elif len(revs) > 1:
            problem = f"{len(revs)} reversals"
        elif revs[0].date != period.start:
            problem = f"reversal dated {revs[0].date}, expected {period.start}"
        elif _sig(revs[0], swap=False) != _sig(acc, swap=True):
            problem = "reversal does not mirror the accrual lines"
        else:
            problem = ""
        rows.append({"accrual": acc.entry_id, "amount": acc.total_debit,
                     "reversal": ",".join(r.entry_id for r in revs), "problem": problem, "ok": not problem})
    bad = [r for r in rows if not r["ok"]]
    if not rows:
        summary = f"no accruals dated in {prior}"
    elif bad:
        summary = f"{len(bad)} of {len(rows)} {prior} accruals not cleanly reversed: " + ", ".join(
            f"{r['accrual']} ({r['problem']})" for r in bad)
    else:
        summary = f"all {len(rows)} {prior} accruals reversed on {period.start}"
    return CheckResult("reversals", "Accrual reversal completeness", not bad, summary, rows)


def check_schedules(accounts: dict[str, Account], gl: dict[str, Decimal], schedules: list[Schedule],
                    period: Period, tolerance: Decimal = Decimal("0.01")) -> CheckResult:
    """GL balance of each prepaid / deferred revenue account equals the unrecognized schedule total."""
    groups: dict[tuple[str, str], list[Schedule]] = {}
    for s in schedules:
        groups.setdefault((s.kind, s.balance_account), []).append(s)
    rows = []
    for (kind, acct), items in sorted(groups.items()):
        expected = sum((remaining_after(s, period) for s in items), ZERO)
        actual = accounts[acct].natural(gl.get(acct, ZERO))
        diff = actual - expected
        rows.append({"kind": kind, "account": acct, "name": accounts[acct].name, "schedules": len(items),
                     "gl": actual, "schedule_remaining": expected, "difference": diff, "ok": abs(diff) <= tolerance})
    bad = [r for r in rows if not r["ok"]]
    if not rows:
        return CheckResult("schedules", "Prepaid and deferred balances match schedules", True, "no schedules")
    summary = (f"{len(rows)} schedule-backed accounts match remaining balances" if not bad else
               ", ".join(f"{r['account']} {r['kind']} off {fmt(r['difference'])}" for r in bad))
    return CheckResult("schedules", "Prepaid and deferred balances match schedules", not bad, summary, rows)


def check_flux(items: list[FluxItem]) -> CheckResult:
    flagged = [i for i in items if i.flagged]
    missing = [i for i in flagged if i.needs_explanation]
    rows = [{"account": i.account, "name": i.name, "variance": i.variance, "pct": i.pct,
             "explanation": i.explanation, "ok": not i.needs_explanation} for i in flagged]
    summary = (f"{len(flagged)} accounts over threshold, all explained" if not missing else
               f"{len(missing)} of {len(flagged)} flagged accounts need an explanation: "
               + ", ".join(i.account for i in missing))
    return CheckResult("flux", "Flux variances explained", not missing, summary, rows)


@dataclass
class TieoutRun:
    results: list[CheckResult]
    adjusted_tb: dict[str, Decimal]
    adjusted_activity: dict[str, Decimal]
    flux_items: list[FluxItem]

    @property
    def passed(self) -> int:
        return sum(r.passed for r in self.results)


def flux_for(cfg: CloseConfig, entries: list[JournalEntry]) -> list[FluxItem]:
    p = cfg.period
    cur_tb = apply_entries(cfg.trial_balance.get(p, {}), entries, p)
    cur_act = apply_entries(cfg.activity.get(p, {}), entries, p)
    return flux(cfg.accounts, cur_tb, cfg.trial_balance.get(p.prev, {}), cur_act, cfg.activity.get(p.prev, {}),
                cfg.flux_abs, cfg.flux_pct, cfg.flux_rule, cfg.flux_explanations)


def run_tieouts(cfg: CloseConfig, entries: list[JournalEntry]) -> TieoutRun:
    """Run every check on the trial balance after this period's generated entries are applied."""
    p = cfg.period
    if p not in cfg.trial_balance:
        raise ValueError(f"trial balance has no rows for {p}")
    tb = apply_entries(cfg.trial_balance[p], entries, p)
    act = apply_entries(cfg.activity.get(p, {}), entries, p)
    results = [check_tb_balanced(tb, f"{p} adjusted: ")]
    if p.prev in cfg.trial_balance and p in cfg.activity:
        results.append(check_rollforward(cfg.accounts, cfg.trial_balance[p.prev], act, tb))
    else:
        results.append(CheckResult("rollforward", "Balance sheet roll-forward", False,
                                   f"needs a {p.prev} trial balance and {p} activity"))
    results.append(check_subledgers(cfg.accounts, tb, cfg.subledgers, p, cfg.subledger_tolerance))
    results.append(check_reversals(cfg.posted_journal + entries, p))
    results.append(check_schedules(cfg.accounts, tb, cfg.schedules, p, cfg.schedule_tolerance))
    items = flux_for(cfg, entries)
    results.append(check_flux(items))
    return TieoutRun(results, tb, act, items)
