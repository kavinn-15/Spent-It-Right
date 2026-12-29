"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    database_url: str = os.getenv(
        "DATABASE_URL",
        "postgresql+psycopg://postgres:postgres@localhost:5432/spend_it_right",
    )
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "")
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    allowed_origins: tuple[str, ...] = tuple(
        o.strip()
        for o in os.getenv("ALLOWED_ORIGINS", "http://localhost:5173").split(",")
        if o.strip()
    )
    model_version: str = os.getenv("MODEL_VERSION", "v0.1.0")
    sim_date: date = date.fromisoformat(os.getenv("SIM_DATE", "2019-08-01"))
    saved_models_dir: Path = Path(os.getenv("SAVED_MODELS_DIR", "ml/saved_models"))
    # Simulated pricing config: ₹ per 1,000 past subscribers (baseline ~₹1,500 per 1k subs, clamped)
    sim_price_rate_per_1k_subs: float = 1500.0
    sim_price_min_rupees: int = 10_000
    sim_price_max_rupees: int = 500_000
    default_reserve_pct: float = 0.15
    concentration_cap_pct: float = 0.30
    trend_beta: float = 0.10


settings = Settings()
