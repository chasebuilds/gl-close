import pytest
from conftest import D, T, accounts

from gl_close.flux import flux, is_flagged
from gl_close.status import normalize_status, progress
from gl_close.tieout import check_flux

ACC = accounts()


@pytest.mark.parametrize("var, pct, rule, want", [
    (D(6000), D(12), "and", True), (D(6000), D(5), "and", False), (D(4000), D(50), "and", False),
    (D(6000), D(5), "or", True), (D(4000), D(50), "or", True), (D(100), D(1), "or", False),
    (D(5000), D(10), "and", True),  # thresholds are inclusive
    (D(-6000), D(-12), "and", True), (D(6000), None, "and", True), (D(0), None, "or", False),
])
def test_is_flagged(var, pct, rule, want):
    assert is_flagged(var, pct, D(5000), D(10), rule) is want


def test_bad_rule():
    with pytest.raises(ValueError):
        is_flagged(D(1), D(1), D(1), D(1), "xor")


def test_flux_basis_sign_and_explanations():
    items = {i.account: i for i in flux(
        ACC, {"1000": D(120000), "2000": D(-30000)}, {"1000": D(100000), "2000": D(-20000)},
        {"4000": D(-60000), "6000": D(1000)}, {"4000": D(-50000), "6000": D(1000)},
        explanations={"1000": "Big collection week"})}
    assert items["1000"].basis == "balance" and items["1000"].variance == D("20000.00") and items["1000"].pct == D("20.0")
    assert items["2000"].current == D(30000)  # liability shown positive
    assert items["4000"].basis == "activity" and items["4000"].variance == D("10000.00")  # revenue up = positive
    assert items["1000"].flagged and not items["1000"].needs_explanation
    assert items["2000"].needs_explanation and items["4000"].needs_explanation
    assert not items["6000"].flagged


def test_flux_skips_all_zero_and_handles_new_balance():
    items = flux(ACC, {"1300": D(8000)}, {}, {}, {})
    assert [i.account for i in items] == ["1300"]
    assert items[0].pct is None and items[0].flagged


def test_check_flux_pass_and_fail():
    ok = flux(ACC, {"1000": D(200000)}, {"1000": D(100000)}, {}, {}, explanations={"1000": "why"})
    assert check_flux(ok).passed
    bad = flux(ACC, {"1000": D(200000)}, {"1000": D(100000)}, {}, {})
    r = check_flux(bad)
    assert not r.passed and "1000" in r.summary


def test_demo_flux(demo_cfg):
    from gl_close.engine import run_close
    items = run_close(demo_cfg).tieouts.flux_items
    flagged = sorted(i.account for i in items if i.flagged)
    assert flagged == ["1200", "2100", "4000", "5000", "6300"]
    assert sorted(i.account for i in items if i.needs_explanation) == ["1200", "5000"]


@pytest.mark.parametrize("raw, want", [("not started", "not_started"), ("Done", "done"), ("in-progress", "in_progress"),
                                       ("WIP", "in_progress"), ("", "not_started"), ("blocked", "blocked")])
def test_normalize_status(raw, want):
    assert normalize_status(raw) == want


def test_normalize_status_rejects_unknown():
    with pytest.raises(ValueError):
        normalize_status("maybe")


def test_progress_counts_hours_and_warnings():
    tasks = [T("a", 4), T("b", 4, ["a"]), T("c", 2, ["b"]), T("d", 10)]
    pr = progress(tasks, {"a": ("done", ""), "c": ("in progress", ""), "d": ("blocked", ""), "zz": ("done", "")})
    assert pr.counts == {"not_started": 1, "in_progress": 1, "done": 1, "blocked": 1}
    assert pr.hours_total == 20 and pr.hours_done == 4 and pr.pct_hours == D("20.0")
    assert any("c: in progress while dependencies are open: b" == w for w in pr.warnings)
    assert any(w.startswith("d: blocked with no note") for w in pr.warnings)
    assert pr.unknown_ids == ["zz"]


def test_progress_empty():
    assert progress([], {}).pct_hours == 0
