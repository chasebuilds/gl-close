import datetime as dt

import pytest

from gl_close.bizcal import BusinessCalendar

US = BusinessCalendar([dt.date(2026, 12, 25), dt.date(2027, 1, 1), dt.date(2027, 1, 18), dt.date(2026, 11, 26)])


def test_bd1_skips_new_years_holiday_and_weekend():
    # 2026-12-31 is a Thursday, 2027-01-01 is a Friday holiday, so BD1 is Monday 2027-01-04
    assert US.bd(dt.date(2026, 12, 31), 1) == dt.date(2027, 1, 4)
    assert US.bd(dt.date(2026, 12, 31), 5) == dt.date(2027, 1, 8)
    assert US.bd(dt.date(2026, 12, 31), 6) == dt.date(2027, 1, 11)


def test_month_end_on_friday():
    cal = BusinessCalendar()
    assert cal.bd(dt.date(2027, 4, 30), 1) == dt.date(2027, 5, 3)


def test_month_end_on_saturday_counts_from_next_monday():
    assert BusinessCalendar().bd(dt.date(2026, 10, 31), 1) == dt.date(2026, 11, 2)


def test_holiday_inside_window():
    # 2027-01-18 (MLK) is skipped: BD11 after 2026-12-31 lands on the 19th
    assert US.bd(dt.date(2026, 12, 31), 10) == dt.date(2027, 1, 15)
    assert US.bd(dt.date(2026, 12, 31), 11) == dt.date(2027, 1, 19)


def test_thanksgiving_close():
    assert US.add_business_days(dt.date(2026, 11, 25), 1) == dt.date(2026, 11, 27)


def test_negative_moves_backward():
    assert US.add_business_days(dt.date(2027, 1, 4), -1) == dt.date(2026, 12, 31)
    assert US.add_business_days(dt.date(2026, 12, 28), -1) == dt.date(2026, 12, 24)


def test_bd_number_is_inverse():
    end = dt.date(2026, 12, 31)
    for n in range(1, 25):
        assert US.bd_number(end, US.bd(end, n)) == n


def test_bd_number_rejects_weekend_and_holiday():
    with pytest.raises(ValueError):
        US.bd_number(dt.date(2026, 12, 31), dt.date(2027, 1, 1))
    with pytest.raises(ValueError):
        US.bd_number(dt.date(2026, 12, 31), dt.date(2027, 1, 2))


def test_bd_zero_rejected():
    with pytest.raises(ValueError):
        US.bd(dt.date(2026, 12, 31), 0)


def test_business_days_between_sign_and_leap_year():
    cal = BusinessCalendar()
    assert cal.business_days_between(dt.date(2028, 2, 25), dt.date(2028, 3, 1)) == 3  # Mon 28, Tue 29, Wed 1
    assert cal.business_days_between(dt.date(2028, 3, 1), dt.date(2028, 2, 25)) == -3
    assert cal.business_days_between(dt.date(2028, 3, 1), dt.date(2028, 3, 1)) == 0
