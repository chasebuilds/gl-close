import datetime as dt
from decimal import Decimal
from pathlib import Path

import pytest

from gl_close.cli import demo_dir
from gl_close.loaders import load_config
from gl_close.model import Account, CloseConfig, Period, Task

DEMO = demo_dir() / "close.toml"


@pytest.fixture
def demo_cfg() -> CloseConfig:
    return load_config(DEMO)


@pytest.fixture
def demo_path() -> Path:
    return DEMO


def D(s) -> Decimal:
    return Decimal(str(s))


def T(id, hours, deps=(), owner="A", due=None) -> Task:
    return Task(id, f"task {id}", owner, D(hours), due, tuple(deps))


def accounts() -> dict[str, Account]:
    rows = [("1000", "Cash", "asset", ""), ("1200", "AR", "asset", "AR"), ("1300", "Prepaid", "asset", ""),
            ("2000", "AP", "liability", "AP"), ("2100", "Accrued", "liability", ""),
            ("2400", "Deferred revenue", "liability", ""), ("3000", "Equity", "equity", ""),
            ("4000", "Revenue", "revenue", ""), ("6000", "Expense", "expense", ""), ("6500", "Insurance", "expense", "")]
    return {a: Account(a, n, t, c) for a, n, t, c in rows}


def mini_cfg(**kw) -> CloseConfig:
    cfg = CloseConfig(company="Test Co", period=Period(2026, 12), accounts=accounts())
    for k, v in kw.items():
        setattr(cfg, k, v)
    return cfg


DEC31 = dt.date(2026, 12, 31)
