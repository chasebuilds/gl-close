import random
from decimal import Decimal

import pytest

from gl_close.money import allocate, fmt, money


@pytest.mark.parametrize("raw, want", [
    ("1,234.50", "1234.50"), ("$99", "99.00"), ("(250.00)", "-250.00"), ("", "0.00"), ("-", "0.00"),
    (0.1, "0.10"), (7, "7.00"), ("2.005", "2.01"), ("-2.005", "-2.01"), (Decimal("3.14159"), "3.14"),
])
def test_money_parses(raw, want):
    assert money(raw) == Decimal(want)


@pytest.mark.parametrize("bad", ["abc", "1.2.3", True, "NaN", "Infinity"])
def test_money_rejects(bad):
    with pytest.raises(ValueError):
        money(bad)


def test_allocate_last_slice_takes_residue():
    assert allocate(Decimal("100.00"), [1, 1, 1]) == [Decimal("33.33"), Decimal("33.33"), Decimal("33.34")]


def test_allocate_rejects_zero_and_negative_weights():
    with pytest.raises(ValueError):
        allocate(Decimal("10"), [0, 0])
    with pytest.raises(ValueError):
        allocate(Decimal("10"), [1, -1])
    assert allocate(Decimal("10"), []) == []


def test_allocate_property_sums_exactly():
    rng = random.Random(1234)
    for _ in range(500):
        total = Decimal(rng.randint(1, 10_000_000)) / 100
        weights = [rng.randint(0, 40) for _ in range(rng.randint(1, 24))]
        if sum(weights) == 0:
            weights[0] = 1
        parts = allocate(total, weights)
        assert sum(parts) == total
        assert all(p == p.quantize(Decimal("0.01")) for p in parts)


def test_fmt():
    assert fmt(Decimal("-1234567.5")) == "-1,234,567.50"
