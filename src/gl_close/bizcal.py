"""Business-day calendar: Monday to Friday minus a holiday list."""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable

ONE = dt.timedelta(days=1)


class BusinessCalendar:
    def __init__(self, holidays: Iterable[dt.date] = ()) -> None:
        self.holidays = frozenset(holidays)

    def is_business_day(self, d: dt.date) -> bool:
        return d.weekday() < 5 and d not in self.holidays

    def add_business_days(self, d: dt.date, n: int) -> dt.date:
        """Move n business days from d (n may be negative). d itself never counts."""
        step = ONE if n >= 0 else -ONE
        left = abs(n)
        while left:
            d += step
            if self.is_business_day(d):
                left -= 1
        return d

    def bd(self, period_end: dt.date, n: int) -> dt.date:
        """Date of close business day n: BD1 is the first business day after period end."""
        if n < 1:
            raise ValueError("business day numbers start at 1")
        return self.add_business_days(period_end, n)

    def bd_number(self, period_end: dt.date, d: dt.date) -> int:
        """Inverse of bd(): which close business day d is. Non-business days raise."""
        if d <= period_end or not self.is_business_day(d):
            raise ValueError(f"{d} is not a close business day after {period_end}")
        return self.business_days_between(period_end, d)

    def business_days_between(self, a: dt.date, b: dt.date) -> int:
        """Business days in (a, b]; negative when b is before a."""
        if b < a:
            return -self.business_days_between(b, a)
        n, d = 0, a
        while d < b:
            d += ONE
            n += self.is_business_day(d)
        return n
