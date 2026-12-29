"""Phase 8: Compare Optimized plan vs Most-Followed baseline, plus Agent-Removal ablation."""

from __future__ import annotations

import json
from pathlib import Path

from backend.optimizer.cp_sat import OptimizerCandidate, optimize_budget
from backend.planner.artifact_store import artifact_store
from backend.planner.orchestrator import build_plan


def run_comparison(budget: int = 1_000_000) -> dict:
    artifact_store.load()
    scored = artifact_store.score_creators_for_brief(
        "Skincare brand awareness targeting young adults while minimizing financial risk"
    )

    # 1. Optimized plan (all agents)
    opt_full = build_plan(
        creator_records=scored,
        rising_topics=artifact_store.rising_topics,
        budget=budget,
        strategy="Balanced",
        tau=artifact_store.tau,
        calibration_residuals=artifact_store.calibration_residuals,
    )["optimization"]

    # 2. Most-followed baseline (sort by subs_as_of desc within budget & 30% cap)
    by_subs = sorted(scored, key=lambda r: -int(r["subs_as_of"]))
    mf_spend = 0
    mf_views = 0
    mf_count = 0
    max_spend = int(budget * 0.85)
    cap = int(budget * 0.30)
    for r in by_subs:
        p = int(r["sim_price"])
        if p <= cap and mf_spend + p <= max_spend:
            mf_spend += p
            mf_views += int(r["p50"])
            mf_count += 1

    # 3. Without Trend Scout (beta=0)
    cands = [
        OptimizerCandidate(
            code=r["code"],
            price=int(r["sim_price"]),
            p10=int(r["p10"]),
            p50=int(r["p50"]),
            p90=int(r["p90"]),
            relevance=float(r.get("relevance", 0.0)),
            trend=float(r.get("trend", 0.0)),
            bucket="Spend Now",
        )
        for r in scored
    ]
    no_trend = optimize_budget(cands, budget=budget, strategy="Balanced", tau=artifact_store.tau, beta=0.0)

    summary = {
        "budget": budget,
        "optimized_plan": {
            "expected_views": opt_full.total_expected_views,
            "spend": opt_full.spend_now + opt_full.check_first,
            "creators": len(opt_full.items),
        },
        "most_followed_baseline": {
            "expected_views": mf_views,
            "spend": mf_spend,
            "creators": mf_count,
        },
        "without_trend_scout": {
            "expected_views": no_trend.total_expected_views,
            "creators": len(no_trend.items),
            "picks_changed": len(
                {it.code for it in opt_full.items} ^ {it.code for it in no_trend.items}
            ),
        },
    }
    out = Path("ml/saved_models/v0.1.0/plan_comparison.json")
    out.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    print(json.dumps(run_comparison(), indent=2))
