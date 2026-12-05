"""Journal entry generation: accruals, auto-reversals, prepaid amortization, deferred revenue releases."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

from .model import Accrual, CloseConfig, JournalEntry, JournalLine, Period, Receipt, Schedule
from .money import ZERO, allocate, money


def add_months(d: dt.date, n: int) -> dt.date:
    """Same day number n months later, clamped to the last day of a short month."""
    p = Period.of(d).shift(n)
    return dt.date(p.year, p.month, min(d.day, p.days))


def schedule_lines(s: Schedule) -> list[tuple[Period, Decimal]]:
    """Amount recognized in each calendar month. Sums to s.amount exactly.

    full_month: the start month counts as a whole month whatever the start day, so a
        12-month schedule gets 12 equal slices starting in the start month.
    daily: the service period runs from the start date up to (not including) the same day
        number `months` later; each month gets amount * its service days / total days.
        So a mid-month start gives a partial first month and a partial last month.
    In both, slices round to cents and the last slice absorbs the residue.
    """
    first = Period.of(s.start)
    if s.convention == "full_month":
        periods = [first.shift(i) for i in range(s.months)]
        return list(zip(periods, allocate(s.amount, [1] * s.months), strict=True))
    end = add_months(s.start, s.months)  # exclusive
    periods, weights = [], []
    p = first
    while p.start < end:
        lo, hi = max(p.start, s.start), min(p.end + dt.timedelta(days=1), end)
        if hi > lo:
            periods.append(p)
            weights.append((hi - lo).days)
        p = p.next
    return list(zip(periods, allocate(s.amount, weights), strict=True))


def recognized_through(s: Schedule, period: Period) -> Decimal:
    return sum((amt for p, amt in schedule_lines(s) if p <= period), ZERO)


def remaining_after(s: Schedule, period: Period) -> Decimal:
    """Unrecognized balance at the end of period (what the balance sheet should carry)."""
    return s.amount - recognized_through(s, period)


def accrual_amount(a: Accrual, period: Period, receipts: list[Receipt]) -> Decimal:
    if a.method == "fixed":
        return money(a.amount)
    if a.method == "run_rate":
        recent = a.history[-a.periods :]
        return money(sum(recent, ZERO) / len(recent))
    # po: goods or services received but not yet invoiced, by PO line
    return sum(
        (max(r.received - r.invoiced, ZERO) for r in receipts if r.accrual_id == a.id and r.period == period),
        ZERO,
    )


def mirror(je: JournalEntry, entry_id: str, date: dt.date, source_rule: str) -> JournalEntry:
    """The reversing entry: same accounts and amounts, debits and credits swapped."""
    lines = tuple(JournalLine(ln.account, ln.credit, ln.debit, f"Reversal: {ln.memo}") for ln in je.lines)
    return JournalEntry(entry_id, date, lines, source_rule, f"Reverse {je.entry_id}", reverses=je.entry_id)


def _two_line(entry_id, date, debit_acct, credit_acct, amount, memo, rule) -> JournalEntry:
    lines = (JournalLine(debit_acct, debit=amount, memo=memo), JournalLine(credit_acct, credit=amount, memo=memo))
    return JournalEntry(entry_id, date, lines, rule, memo)


def accrual_entries(cfg: CloseConfig) -> list[JournalEntry]:
    out = []
    p = cfg.period
    for a in cfg.accruals:
        amt = accrual_amount(a, p, cfg.receipts)
        if amt <= 0:
            continue
        acc = _two_line(f"ACR-{p}-{a.id}", p.end, a.debit_account, a.credit_account, amt,
                        f"{a.name} accrual {p} ({a.method})", f"accrual:{a.id}")
        out.append(acc)
        out.append(mirror(acc, f"REV-{p}-{a.id}", p.next.start, f"reversal:{a.id}"))
    return out


def schedule_entries(cfg: CloseConfig) -> list[JournalEntry]:
    out = []
    p = cfg.period
    for s in cfg.schedules:
        amt = dict(schedule_lines(s)).get(p, ZERO)
        if amt <= 0:
            continue
        if s.kind == "prepaid":
            out.append(_two_line(f"PPD-{p}-{s.id}", p.end, s.pl_account, s.balance_account, amt,
                                 f"{s.name} amortization {p}", f"prepaid:{s.id}"))
        else:
            out.append(_two_line(f"DRR-{p}-{s.id}", p.end, s.balance_account, s.pl_account, amt,
                                 f"{s.name} revenue release {p}", f"deferred:{s.id}"))
    return out


def generate_entries(cfg: CloseConfig) -> list[JournalEntry]:
    entries = accrual_entries(cfg) + schedule_entries(cfg)
    unbalanced = [je.entry_id for je in entries if not je.balanced]
    if unbalanced:  # cannot happen with two-line entries; kept as a hard guard
        raise AssertionError(f"unbalanced entries generated: {unbalanced}")
    unknown = sorted({ln.account for je in entries for ln in je.lines} - set(cfg.accounts))
    if unknown:
        raise ValueError(f"entries post to accounts missing from the chart: {', '.join(unknown)}")
    return entries


def apply_entries(balances: dict[str, Decimal], entries: list[JournalEntry], period: Period) -> dict[str, Decimal]:
    """Net-debit balances plus every entry line dated inside period."""
    out = dict(balances)
    for je in entries:
        if je.date in period:
            for ln in je.lines:
                out[ln.account] = out.get(ln.account, ZERO) + ln.net
    return out


JE_FIELDS = ["entry_id", "date", "account", "debit", "credit", "memo", "source_rule", "reverses"]


def je_rows(entries: list[JournalEntry]) -> list[dict[str, str]]:
    return [
        {"entry_id": je.entry_id, "date": je.date.isoformat(), "account": ln.account,
         "debit": f"{ln.debit:.2f}", "credit": f"{ln.credit:.2f}", "memo": ln.memo,
         "source_rule": je.source_rule, "reverses": je.reverses}
        for je in entries for ln in je.lines
    ]


def summarize(entries: list[JournalEntry]) -> list[dict[str, object]]:
    """Count and total debits by entry kind (accrual, reversal, prepaid, deferred)."""
    order = ["accrual", "reversal", "prepaid", "deferred"]
    groups: dict[str, list[JournalEntry]] = {}
    for je in entries:
        groups.setdefault(je.kind, []).append(je)
    kinds = [k for k in order if k in groups] + sorted(set(groups) - set(order))
    return [{"kind": k, "entries": len(groups[k]), "total": sum((je.total_debit for je in groups[k]), ZERO)}
            for k in kinds]
