"""Simulated sponsorship pricing from past subscribers (independent of ML model)."""

from __future__ import annotations

import hashlib
import numpy as np

from backend.config import settings


def _seeded_factor(creator_code: str, seed: int = 42) -> float:
    """Deterministic pseudo-random multiplier in [0.75, 1.35] per creator_code."""
    digest = hashlib.sha256(f"{seed}:{creator_code}".encode("utf-8")).digest()
    val = int.from_bytes(digest[:4], "big") / (2**32 - 1)
    return 0.75 + 0.60 * val


def compute_simulated_prices(
    creator_code: str,
    subs_as_of: int,
    seed: int = 42,
) -> dict[str, int]:
    """Return SIMULATED low, middle, and high whole-rupee prices."""
    base = (max(1, subs_as_of) / 1000.0) * settings.sim_price_rate_per_1k_subs
    mid = base * _seeded_factor(creator_code, seed=seed)
    mid_clamped = int(
        round(
            np.clip(
                mid,
                settings.sim_price_min_rupees,
                settings.sim_price_max_rupees,
            )
        )
    )
    low = max(settings.sim_price_min_rupees, int(round(mid_clamped * 0.80)))
    high = min(settings.sim_price_max_rupees, int(round(mid_clamped * 1.25)))
    return {
        "low": low,
        "middle": mid_clamped,
        "high": high,
    }
