"""Plain data types shared by every module."""

from __future__ import annotations

import calendar
import datetime as dt
from dataclasses import dataclass, field
from decimal import Decimal

from .money import ZERO

ACCOUNT_TYPES = ("asset", "liability", "equity", "revenue", "expense")
CREDIT_NORMAL = ("liability", "equity", "revenue")


@dataclass(frozen=True, order=True)
class Period:
    """A calendar month, written YYYY-MM."""

    year: int
    month: int

    def __post_init__(self) -> None:
        if not 1 <= self.month <= 12:
            raise ValueError(f"bad month: {self.month}")

    @classmethod
    def parse(cls, text: str) -> Period:
        try:
            y, m = str(text).strip().split("-")[:2]
            return cls(int(y), int(m))
        except (ValueError, TypeError) as exc:
            raise ValueError(f"period must look like 2026-12, got {text!r}") from exc

    @classmethod
    def of(cls, d: dt.date) -> Period:
        return cls(d.year, d.month)

    @property
    def start(self) -> dt.date:
        return dt.date(self.year, self.month, 1)

    @property
    def end(self) -> dt.date:
        return dt.date(self.year, self.month, self.days)

    @property
    def days(self) -> int:
        return calendar.monthrange(self.year, self.month)[1]

    def shift(self, n: int) -> Period:
        idx = self.year * 12 + (self.month - 1) + n
        return Period(idx // 12, idx % 12 + 1)

    @property
    def next(self) -> Period:
        return self.shift(1)

    @property
    def prev(self) -> Period:
        return self.shift(-1)

    def __contains__(self, d: object) -> bool:
        return isinstance(d, dt.date) and (d.year, d.month) == (self.year, self.month)

    def __str__(self) -> str:
        return f"{self.year:04d}-{self.month:02d}"


@dataclass(frozen=True)
class Account:
    number: str
    name: str
    type: str
    control: str = ""

    def __post_init__(self) -> None:
        if self.type not in ACCOUNT_TYPES:
            raise ValueError(f"account {self.number}: type must be one of {ACCOUNT_TYPES}, got {self.type!r}")

    @property
    def credit_normal(self) -> bool:
        return self.type in CREDIT_NORMAL

    @property
    def balance_sheet(self) -> bool:
        return self.type in ("asset", "liability", "equity")

    def natural(self, net_debit: Decimal) -> Decimal:
        """Net debit amount expressed in this account's normal-balance sign."""
        return -net_debit if self.credit_normal else net_debit


@dataclass(frozen=True)
class JournalLine:
    account: str
    debit: Decimal = ZERO
    credit: Decimal = ZERO
    memo: str = ""

    @property
    def net(self) -> Decimal:
        return self.debit - self.credit


@dataclass(frozen=True)
class JournalEntry:
    entry_id: str
    date: dt.date
    lines: tuple[JournalLine, ...]
    source_rule: str
    memo: str = ""
    reverses: str = ""

    @property
    def total_debit(self) -> Decimal:
        return sum((ln.debit for ln in self.lines), ZERO)

    @property
    def total_credit(self) -> Decimal:
        return sum((ln.credit for ln in self.lines), ZERO)

    @property
    def balanced(self) -> bool:
        return self.total_debit == self.total_credit

    @property
    def kind(self) -> str:
        return self.source_rule.split(":", 1)[0]


@dataclass(frozen=True)
class Accrual:
    id: str
    name: str
    method: str  # fixed | run_rate | po
    debit_account: str
    credit_account: str
    amount: Decimal | None = None
    history: tuple[Decimal, ...] = ()
    periods: int = 3

    def __post_init__(self) -> None:
        if self.method not in ("fixed", "run_rate", "po"):
            raise ValueError(f"accrual {self.id}: method must be fixed, run_rate or po")
        if self.method == "fixed" and self.amount is None:
            raise ValueError(f"accrual {self.id}: fixed method needs amount")
        if self.method == "run_rate" and (self.periods < 1 or len(self.history) < self.periods):
            raise ValueError(f"accrual {self.id}: run_rate needs at least {self.periods} history values")


@dataclass(frozen=True)
class Schedule:
    """A prepaid expense or a deferred revenue contract spread over service months."""

    id: str
    name: str
    kind: str  # prepaid | deferred
    amount: Decimal
    start: dt.date
    months: int
    convention: str  # full_month | daily
    balance_account: str  # prepaid asset or deferred revenue liability
    pl_account: str  # expense or revenue

    def __post_init__(self) -> None:
        if self.kind not in ("prepaid", "deferred"):
            raise ValueError(f"schedule {self.id}: kind must be prepaid or deferred")
        if self.convention not in ("full_month", "daily"):
            raise ValueError(f"schedule {self.id}: convention must be full_month or daily")
        if self.months < 1:
            raise ValueError(f"schedule {self.id}: months must be at least 1")
        if self.amount <= 0:
            raise ValueError(f"schedule {self.id}: amount must be positive")


@dataclass(frozen=True)
class Task:
    id: str
    name: str
    owner: str
    hours: Decimal
    due_bd: int | None = None
    depends: tuple[str, ...] = ()


@dataclass(frozen=True)
class Receipt:
    po: str
    vendor: str
    accrual_id: str
    period: Period
    received: Decimal
    invoiced: Decimal


@dataclass(frozen=True)
class SubledgerBalance:
    period: Period
    control: str
    accounts: tuple[str, ...]
    balance: Decimal


@dataclass
class CloseConfig:
    company: str
    period: Period
    accounts: dict[str, Account]
    trial_balance: dict[Period, dict[str, Decimal]] = field(default_factory=dict)
    activity: dict[Period, dict[str, Decimal]] = field(default_factory=dict)
    holidays: frozenset[dt.date] = frozenset()
    deadline_bd: int = 5
    capacity_hours: Decimal = Decimal(8)
    subledger_tolerance: Decimal = Decimal("1.00")
    schedule_tolerance: Decimal = Decimal("0.01")
    flux_abs: Decimal = Decimal("5000.00")
    flux_pct: Decimal = Decimal("10")
    flux_rule: str = "and"
    accruals: list[Accrual] = field(default_factory=list)
    schedules: list[Schedule] = field(default_factory=list)
    tasks: list[Task] = field(default_factory=list)
    receipts: list[Receipt] = field(default_factory=list)
    subledgers: list[SubledgerBalance] = field(default_factory=list)
    posted_journal: list[JournalEntry] = field(default_factory=list)
    flux_explanations: dict[str, str] = field(default_factory=dict)
    status: dict[str, tuple[str, str]] = field(default_factory=dict)
