"""Calibrate relevance threshold tau on 5 sample briefs (no test-period data)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from backend.planner.artifact_store import artifact_store

SAMPLE_BRIEFS = [
    "Skincare routine and moisturizer review for young adults",
    "Budget gaming laptop and PC hardware benchmarks",
    "Quick vegetarian Indian home cooking recipes",
    "Personal finance, mutual funds and student budgeting",
    "Beginner Python programming and machine learning tutorials",
]


def main() -> None:
    artifact_store.load()
    if not artifact_store.loaded:
        print("Artifacts not loaded yet. Run train_models.py first.")
        return

    all_top_sims: list[float] = []
    for brief in SAMPLE_BRIEFS:
        scored = artifact_store.score_creators_for_brief(brief)
        sims = sorted([r["relevance"] for r in scored], reverse=True)
        p90_sim = float(np.quantile(sims, 0.85))
        all_top_sims.append(p90_sim)
        print(f"Brief: {brief[:45]}... | top={sims[0]:.3f}, p85={p90_sim:.3f}, median={np.median(sims):.3f}")

    tau = round(float(np.median(all_top_sims)), 3)
    out = Path("ml/saved_models/v0.1.0/tau_config.json")
    out.write_text(json.dumps({"tau": tau, "sample_briefs": SAMPLE_BRIEFS}, indent=2), encoding="utf-8")
    print(f"Saved calibrated tau={tau} to {out}")


if __name__ == "__main__":
    main()
