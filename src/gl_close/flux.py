"""Flux analysis: period-over-period variance per account, flagged above $ and % thresholds.

Balance sheet accounts compare ending balances; income statement accounts compare the
period's activity (TB balances for P&L accounts are usually year-to-date). Amounts are
in each account's normal-balance sign, so revenue going up is a positive variance.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from .model import Account
from .money import ZERO, money


@dataclass
class FluxItem:
    account: str
    name: str
    basis: str  # balance | activity
    current: Decimal
    prior: Decimal
    variance: Decimal
    pct: Decimal | None  # None when prior is zero
    flagged: bool
    explanation: str = ""

    @property
    def needs_explanation(self) -> bool:
        return self.flagged and not self.explanation.strip()


def is_flagged(variance: Decimal, pct: Decimal | None, abs_th: Decimal, pct_th: Decimal, rule: str) -> bool:
    """rule 'and': both thresholds crossed (a new balance from zero counts as over the % line).
    rule 'or': either one crossed."""
    over_abs = abs(variance) >= abs_th
    over_pct = (variance != 0) if pct is None else abs(pct) >= pct_th
    if rule == "and":
        return over_abs and over_pct
    if rule == "or":
        return over_abs or over_pct
    raise ValueError("flux rule must be 'and' or 'or'")


def flux(
    accounts: dict[str, Account],
    cur_tb: dict[str, Decimal],
    prior_tb: dict[str, Decimal],
    cur_act: dict[str, Decimal],
    prior_act: dict[str, Decimal],
    abs_th: Decimal = Decimal("5000"),
    pct_th: Decimal = Decimal("10"),
    rule: str = "and",
    explanations: dict[str, str] | None = None,
) -> list[FluxItem]:
    explanations = explanations or {}
    out = []
    for num in sorted(accounts):
        a = accounts[num]
        if a.balance_sheet:
            basis, cur, pri = "balance", cur_tb.get(num, ZERO), prior_tb.get(num, ZERO)
        else:
            basis, cur, pri = "activity", cur_act.get(num, ZERO), prior_act.get(num, ZERO)
        cur, pri = a.natural(cur), a.natural(pri)
        if cur == 0 and pri == 0:
            continue
        var = cur - pri
        pct = None if pri == 0 else (var / abs(pri) * 100).quantize(Decimal("0.1"))
        out.append(FluxItem(num, a.name, basis, cur, pri, money(var), pct,
                            is_flagged(var, pct, abs_th, pct_th, rule), explanations.get(num, "")))
    return out
