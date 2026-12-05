"""Decimal money helpers. Every amount in gl-close is a Decimal quantized to cents."""

from __future__ import annotations

from collections.abc import Iterable
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


def money(value: object) -> Decimal:
    """Parse a number, string or Decimal into cents (half-up rounding).

    Accepts "1,234.50", "$1,234.50", "(250.00)" for negatives, and blank as zero.
    Floats go through repr() so TOML floats like 0.1 do not pick up binary noise.
    """
    if isinstance(value, bool):
        raise ValueError(f"not a money amount: {value!r}")
    if isinstance(value, Decimal):
        d = value
    elif isinstance(value, float):
        d = Decimal(repr(value))
    elif isinstance(value, int):
        d = Decimal(value)
    else:
        s = str(value).strip().replace(",", "").replace("$", "")
        if s in ("", "-"):
            return ZERO
        if s.startswith("(") and s.endswith(")"):
            s = "-" + s[1:-1]
        try:
            d = Decimal(s)
        except InvalidOperation as exc:
            raise ValueError(f"not a money amount: {value!r}") from exc
    if not d.is_finite():
        raise ValueError(f"not a money amount: {value!r}")
    return d.quantize(CENT, rounding=ROUND_HALF_UP)


def allocate(total: Decimal, weights: Iterable[Decimal | int]) -> list[Decimal]:
    """Split total by weights, rounding each slice to cents.

    The last slice absorbs the rounding residue, so the slices always sum to total exactly.
    """
    total = money(total)
    ws = [Decimal(w) for w in weights]
    if not ws:
        return []
    if any(w < 0 for w in ws):
        raise ValueError("weights must be non-negative")
    wsum = sum(ws)
    if wsum == 0:
        raise ValueError("weights sum to zero")
    out: list[Decimal] = []
    for w in ws[:-1]:
        out.append(money(total * w / wsum))
    out.append(total - sum(out, ZERO))
    return out


def fmt(d: Decimal) -> str:
    """1234.5 -> '1,234.50'."""
    return f"{money(d):,.2f}"
