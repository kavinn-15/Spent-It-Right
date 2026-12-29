"""Validate that LLM-generated explanations contain no unsupported numbers."""

from __future__ import annotations

import re

_NUMBER_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")


def extract_numbers(text: str) -> list[float]:
    """Extract all numeric values from text, normalizing commas."""
    out: list[float] = []
    for tok in _NUMBER_RE.findall(text):
        try:
            out.append(float(tok.replace(",", "")))
        except ValueError:
            continue
    return out


def validate_explanation_numbers(
    text: str,
    allowed_numbers: set[float] | list[float],
    rel_tol: float = 0.01,
) -> bool:
    """Return True iff every number in `text` matches a value in `allowed_numbers`."""
    allowed = [float(x) for x in allowed_numbers]
    for val in extract_numbers(text):
        if any(
            abs(val - ref) <= max(1e-6, rel_tol * max(1.0, abs(ref)))
            for ref in allowed
        ):
            continue
        return False
    return True


def safe_explanation(
    candidate_text: str | None,
    allowed_numbers: set[float] | list[float],
    fallback_template: str,
) -> str:
    """Return candidate_text if valid, otherwise fallback_template."""
    if candidate_text and validate_explanation_numbers(candidate_text, allowed_numbers):
        return candidate_text
    return fallback_template
