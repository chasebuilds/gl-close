import shutil

import pytest

from gl_close.loaders import InputError, load_config
from gl_close.model import Period


def copy_demo(tmp_path, demo_path):
    dst = tmp_path / "pkg"
    shutil.copytree(demo_path.parent, dst)
    return dst


def test_demo_loads(demo_cfg):
    assert demo_cfg.period == Period(2026, 12)
    assert len(demo_cfg.accounts) == 25 and len(demo_cfg.tasks) == 14
    assert {a.method for a in demo_cfg.accruals} == {"fixed", "run_rate", "po"}
    assert len(demo_cfg.posted_journal) == 5


def test_period_override(demo_path):
    assert load_config(demo_path, "2026-11").period == Period(2026, 11)


def test_unknown_account_in_tb(tmp_path, demo_path):
    d = copy_demo(tmp_path, demo_path)
    with open(d / "trial_balance.csv", "a", encoding="utf-8") as fh:
        fh.write("2026-12,9999,1.00,0.00\n")
    with pytest.raises(InputError, match="9999"):
        load_config(d / "close.toml")


def test_missing_file(tmp_path, demo_path):
    d = copy_demo(tmp_path, demo_path)
    (d / "tasks.csv").unlink()
    with pytest.raises(InputError, match="tasks file not found"):
        load_config(d / "close.toml")


def test_bad_toml(tmp_path):
    f = tmp_path / "close.toml"
    f.write_text("period = [", encoding="utf-8")
    with pytest.raises(InputError):
        load_config(f)


def test_bad_account_type(tmp_path, demo_path):
    d = copy_demo(tmp_path, demo_path)
    with open(d / "accounts.csv", "a", encoding="utf-8") as fh:
        fh.write("7000,Odd,income,\n")
    with pytest.raises(InputError, match="type must be"):
        load_config(d / "close.toml")


def test_accrual_pointing_at_unknown_account(tmp_path, demo_path):
    d = copy_demo(tmp_path, demo_path)
    toml = (d / "close.toml").read_text(encoding="utf-8").replace('debit = "6300"', 'debit = "6399"')
    (d / "close.toml").write_text(toml, encoding="utf-8")
    with pytest.raises(InputError, match="6399"):
        load_config(d / "close.toml")


def test_bad_period():
    with pytest.raises(ValueError):
        Period.parse("Dec 2026")
    assert Period.parse("2026-12").next == Period(2027, 1)
    assert Period(2027, 1).prev == Period(2026, 12)
