"""Load a close package: one TOML file that names CSV files next to it."""

from __future__ import annotations

import csv
import datetime as dt
import tomllib
from decimal import Decimal
from pathlib import Path

from .model import (
    Account,
    Accrual,
    CloseConfig,
    JournalEntry,
    JournalLine,
    Period,
    Receipt,
    Schedule,
    SubledgerBalance,
    Task,
)
from .money import ZERO, money


class InputError(ValueError):
    pass


def read_csv(path: Path) -> list[dict[str, str]]:
    with open(path, newline="", encoding="utf-8-sig") as fh:
        return [{(k or "").strip(): (v or "").strip() for k, v in row.items()} for row in csv.DictReader(fh)]


def _need(row: dict[str, str], key: str, where: str) -> str:
    if not row.get(key):
        raise InputError(f"{where}: missing {key!r}")
    return row[key]


def _date(v: object, where: str) -> dt.date:
    if isinstance(v, dt.date):
        return v
    try:
        return dt.date.fromisoformat(str(v).strip())
    except ValueError as exc:
        raise InputError(f"{where}: bad date {v!r}") from exc


def parse_accounts(rows: list[dict[str, str]]) -> dict[str, Account]:
    out = {}
    for i, r in enumerate(rows, 2):
        num = _need(r, "account", f"accounts line {i}")
        if num in out:
            raise InputError(f"accounts line {i}: duplicate account {num}")
        try:
            out[num] = Account(num, r.get("name", ""), r.get("type", "").lower(), r.get("control", ""))
        except ValueError as exc:
            raise InputError(f"accounts line {i}: {exc}") from exc
    return out


def parse_balances(rows: list[dict[str, str]], accounts: dict[str, Account], label: str) -> dict[Period, dict[str, Decimal]]:
    """Rows of period,account,debit,credit -> {period: {account: net debit}}."""
    out: dict[Period, dict[str, Decimal]] = {}
    for i, r in enumerate(rows, 2):
        where = f"{label} line {i}"
        acct = _need(r, "account", where)
        if acct not in accounts:
            raise InputError(f"{where}: account {acct} is not in the chart of accounts")
        try:
            p = Period.parse(_need(r, "period", where))
            net = money(r.get("debit", "")) - money(r.get("credit", ""))
        except ValueError as exc:
            raise InputError(f"{where}: {exc}") from exc
        bucket = out.setdefault(p, {})
        bucket[acct] = bucket.get(acct, ZERO) + net
    return out


def parse_tasks(rows: list[dict[str, str]]) -> list[Task]:
    out = []
    for i, r in enumerate(rows, 2):
        where = f"tasks line {i}"
        due = r.get("due_bd", "")
        try:
            hours = Decimal(r.get("hours") or "0")
        except ArithmeticError as exc:
            raise InputError(f"{where}: bad hours {r.get('hours')!r}") from exc
        deps = tuple(d.strip() for d in r.get("depends", "").replace(",", ";").split(";") if d.strip())
        out.append(Task(_need(r, "id", where), r.get("name", ""), r.get("owner", ""), hours,
                        int(due) if due else None, deps))
    return out


def parse_journal(rows: list[dict[str, str]]) -> list[JournalEntry]:
    grouped: dict[str, list[dict[str, str]]] = {}
    for i, r in enumerate(rows, 2):
        grouped.setdefault(_need(r, "entry_id", f"journal line {i}"), []).append(r)
    out = []
    for eid, rs in grouped.items():
        lines = tuple(JournalLine(r["account"], money(r.get("debit", "")), money(r.get("credit", "")), r.get("memo", ""))
                      for r in rs)
        out.append(JournalEntry(eid, _date(rs[0].get("date"), f"journal {eid}"), lines,
                                rs[0].get("source_rule", "manual"), rs[0].get("memo", ""), rs[0].get("reverses", "")))
    return out


def _accrual(d: dict, i: int) -> Accrual:
    try:
        return Accrual(
            id=str(d["id"]), name=str(d.get("name", d["id"])), method=str(d.get("method", "fixed")),
            debit_account=str(d["debit"]), credit_account=str(d["credit"]),
            amount=money(d["amount"]) if "amount" in d else None,
            history=tuple(money(h) for h in d.get("history", [])), periods=int(d.get("periods", 3)),
        )
    except KeyError as exc:
        raise InputError(f"accrual #{i}: missing {exc.args[0]!r}") from exc
    except ValueError as exc:
        raise InputError(f"accrual #{i}: {exc}") from exc


def _schedule(d: dict, kind: str, i: int) -> Schedule:
    bal, pl = ("asset_account", "expense_account") if kind == "prepaid" else ("liability_account", "revenue_account")
    try:
        return Schedule(
            id=str(d["id"]), name=str(d.get("name", d["id"])), kind=kind, amount=money(d["amount"]),
            start=_date(d["start"], f"{kind} {d['id']}"), months=int(d["months"]),
            convention=str(d.get("convention", "full_month")), balance_account=str(d[bal]), pl_account=str(d[pl]),
        )
    except KeyError as exc:
        raise InputError(f"{kind} #{i}: missing {exc.args[0]!r}") from exc
    except ValueError as exc:
        raise InputError(f"{kind} #{i}: {exc}") from exc


def load_config(path: str | Path, period: str | None = None) -> CloseConfig:
    path = Path(path)
    try:
        with open(path, "rb") as fh:
            doc = tomllib.load(fh)
    except tomllib.TOMLDecodeError as exc:
        raise InputError(f"{path}: {exc}") from exc
    base = path.parent
    files = doc.get("files", {})

    def rows(key: str, required: bool = False) -> list[dict[str, str]]:
        name = files.get(key)
        if not name:
            if required:
                raise InputError(f"[files] needs {key}")
            return []
        f = base / name
        if not f.exists():
            raise InputError(f"{key} file not found: {f}")
        return read_csv(f)

    accounts = parse_accounts(rows("accounts", True))
    cal, tie, fx = doc.get("calendar", {}), doc.get("tieout", {}), doc.get("flux", {})
    try:
        cfg = CloseConfig(
            company=str(doc.get("company", "Unnamed company")),
            period=Period.parse(period or doc["period"]),
            accounts=accounts,
            holidays=frozenset(_date(h, "calendar.holidays") for h in cal.get("holidays", [])),
            deadline_bd=int(cal.get("deadline_bd", 5)),
            capacity_hours=Decimal(str(cal.get("capacity_hours", 8))),
            subledger_tolerance=money(tie.get("subledger_tolerance", "1.00")),
            schedule_tolerance=money(tie.get("schedule_tolerance", "0.01")),
            flux_abs=money(fx.get("abs_threshold", "5000")),
            flux_pct=Decimal(str(fx.get("pct_threshold", 10))),
            flux_rule=str(fx.get("rule", "and")),
        )
    except KeyError as exc:
        raise InputError(f"{path}: missing {exc.args[0]!r}") from exc
    if cfg.flux_rule not in ("and", "or"):
        raise InputError("flux.rule must be 'and' or 'or'")
    cfg.trial_balance = parse_balances(rows("trial_balance", True), accounts, "trial_balance")
    cfg.activity = parse_balances(rows("activity"), accounts, "activity")
    cfg.accruals = [_accrual(d, i) for i, d in enumerate(doc.get("accrual", []), 1)]
    cfg.schedules = ([_schedule(d, "prepaid", i) for i, d in enumerate(doc.get("prepaid", []), 1)]
                     + [_schedule(d, "deferred", i) for i, d in enumerate(doc.get("deferred_revenue", []), 1)])
    cfg.tasks = parse_tasks(rows("tasks"))
    cfg.receipts = [Receipt(r["po"], r.get("vendor", ""), r["accrual_id"], Period.parse(r["period"]),
                            money(r.get("received", "")), money(r.get("invoiced", ""))) for r in rows("receipts")]
    cfg.subledgers = [SubledgerBalance(Period.parse(r["period"]), r["control"],
                                       tuple(a.strip() for a in r["accounts"].split(";") if a.strip()),
                                       money(r["balance"])) for r in rows("subledgers")]
    cfg.posted_journal = parse_journal(rows("posted_journal"))
    cfg.flux_explanations = {r["account"]: r.get("explanation", "") for r in rows("flux_explanations")}
    cfg.status = {r["task_id"]: (r.get("status", ""), r.get("note", "")) for r in rows("status")}
    for a in cfg.accruals:
        for acct in (a.debit_account, a.credit_account):
            if acct not in accounts:
                raise InputError(f"accrual {a.id}: account {acct} is not in the chart of accounts")
    for s in cfg.schedules:
        for acct in (s.balance_account, s.pl_account):
            if acct not in accounts:
                raise InputError(f"{s.kind} {s.id}: account {acct} is not in the chart of accounts")
    return cfg
