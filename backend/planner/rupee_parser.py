"""Deterministic parser for Indian rupee amounts (lakh, crore, k, commas)."""

from __future__ import annotations

import re

_RUPEE_PATTERN = re.compile(
    r"(?:₹|rs\.?|inr)?\s*(\d[\d,]*(?:\.\d+)?)\s*(crore|cr|lakh|lac|lakhs|lacs|k|m)?\b",
    re.IGNORECASE,
)

_MULTIPLIERS = {
    "crore": 10_000_000,
    "cr": 10_000_000,
    "lakh": 100_000,
    "lac": 100_000,
    "lakhs": 100_000,
    "lacs": 100_000,
    "k": 1_000,
    "m": 1_000_000,
}


def parse_rupee_amount(text: str) -> int | None:
    """Extract a whole-rupee integer from text, or None if no valid amount is found."""
    if not text:
        return None
    matches = list(_RUPEE_PATTERN.finditer(text))
    if not matches:
        return None

    best_val: int | None = None
    for m in matches:
        raw_num = m.group(1).replace(",", "")
        unit = (m.group(2) or "").lower()
        try:
            num = float(raw_num)
        except ValueError:
            continue
        mult = _MULTIPLIERS.get(unit, 1)
        val = int(round(num * mult))
        # Ignore tiny stray numbers like "2 posts" when looking for a budget
        if val >= 1_000 or unit:
            best_val = val
            break
    return best_val


def format_inr(amount: int) -> str:
    """Format whole rupees in Indian numbering (e.g. 1000000 -> ₹10,00,000)."""
    sign = "-" if amount < 0 else ""
    s = str(abs(int(amount)))
    if len(s) <= 3:
        return f"{sign}₹{s}"
    last3 = s[-3:]
    rest = s[:-3]
    groups = []
    while len(rest) > 2:
        groups.append(rest[-2:])
        rest = rest[:-2]
    if rest:
        groups.append(rest)
    groups.reverse()
    return f"{sign}₹{','.join(groups)},{last3}"
