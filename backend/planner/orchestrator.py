"""Central Campaign Planner orchestration: agents -> conflicts -> optimizer -> audit loop."""

from __future__ import annotations

import uuid
from dataclasses import asdict
from typing import Any

from backend.agents.campaign_auditor import evaluate_campaign_auditor
from backend.agents.conflicts import ConflictDecision, resolve_creator_conflict
from backend.agents.influencer_intel import evaluate_influencer_intel
from backend.agents.schema import AgentMessage
from backend.agents.trend_scout import evaluate_trend_scout
from backend.config import settings
from backend.optimizer.cp_sat import OptimizationResult, OptimizerCandidate, optimize_budget
from backend.planner.gemini_client import word_plan_explanation


def build_plan(
    *,
    creator_records: list[dict[str, Any]],
    rising_topics: list[dict[str, Any]],
    budget: int,
    strategy: str = "Balanced",
    tau: float = 0.0,
    overrides: dict[str, str] | None = None,
    calibration_residuals: list[float] | None = None,
    as_of_date: str | None = None,
) -> dict[str, Any]:
    """Run Trend Scout, Influencer Intel, Auditor, Conflict Rules, and CP-SAT Optimizer."""
    run_id = str(uuid.uuid4())
    sim_date_str = as_of_date or settings.sim_date.isoformat()
    overrides = overrides or {}

    trend_map = {
        r["code"]: {"trend": float(r.get("trend", 0.0)), "topics": r.get("rising_topics", [])}
        for r in creator_records
    }
    trend_msgs = evaluate_trend_scout(run_id, sim_date_str, trend_map, rising_topics)
    intel_msgs = evaluate_influencer_intel(run_id, sim_date_str, creator_records, tau=tau)
    auditor_msgs = evaluate_campaign_auditor(
        run_id, sim_date_str, creator_records, budget=budget, concentration_cap_pct=settings.concentration_cap_pct
    )
    all_messages: list[AgentMessage] = trend_msgs + intel_msgs + auditor_msgs

    decisions: dict[str, ConflictDecision] = {}
    candidates: list[OptimizerCandidate] = []

    for rec in creator_records:
        code = rec["code"]
        dec = resolve_creator_conflict(
            code,
            all_messages,
            price=int(rec["sim_price"]),
            budget=budget,
            concentration_cap_pct=settings.concentration_cap_pct,
            relevance=float(rec.get("relevance", 0.0)),
            tau=tau,
            p10=int(rec["p10"]),
            p50=int(rec["p50"]),
            p90=int(rec["p90"]),
            trend=float(rec.get("trend", 0.0)),
            user_override=overrides.get(code),
        )
        decisions[code] = dec
        forced_posts = 1 if overrides.get(code) == "include" else None
        candidates.append(
            OptimizerCandidate(
                code=code,
                price=int(rec["sim_price"]),
                p10=int(rec["p10"]),
                p50=int(rec["p50"]),
                p90=int(rec["p90"]),
                relevance=float(rec.get("relevance", 0.0)),
                trend=float(rec.get("trend", 0.0)),
                bucket="Check First" if dec.bucket == "Check First" else "Spend Now",
                excluded=dec.excluded,
                forced_posts=forced_posts,
            )
        )

    # Final audit loop (at most 2 re-optimizations)
    opt_result: OptimizationResult = optimize_budget(
        candidates,
        budget=budget,
        strategy=strategy,
        tau=tau,
        calibration_residuals=calibration_residuals,
    )

    for _ in range(2):
        if not opt_result.feasible:
            break
        cap_limit = int(budget * settings.concentration_cap_pct)
        violating = {it.code for it in opt_result.items if it.amount > cap_limit}
        if not violating:
            break
        candidates = [
            OptimizerCandidate(
                code=c.code,
                price=c.price,
                p10=c.p10,
                p50=c.p50,
                p90=c.p90,
                relevance=c.relevance,
                trend=c.trend,
                bucket=c.bucket,
                excluded=c.excluded or (c.code in violating),
                forced_posts=c.forced_posts,
            )
            for c in candidates
        ]
        opt_result = optimize_budget(
            candidates,
            budget=budget,
            strategy=strategy,
            tau=tau,
            calibration_residuals=calibration_residuals,
        )

    explanation = word_plan_explanation(
        {
            "budget": budget,
            "spend_now": opt_result.spend_now,
            "check_first": opt_result.check_first,
            "hold_back": opt_result.hold_back,
            "total_expected_views": opt_result.total_expected_views,
            "creator_count": len(opt_result.items),
            "sim_date": sim_date_str,
            "strategy": strategy,
        }
    )

    return {
        "run_id": run_id,
        "sim_date": sim_date_str,
        "optimization": opt_result,
        "decisions": {k: asdict(v) for k, v in decisions.items()},
        "agent_messages": [m.to_dict() for m in all_messages],
        "explanation": explanation,
    }


def check_ambiguity_materiality(
    creator_records: list[dict[str, Any]],
    rising_topics: list[dict[str, Any]],
    budget: int,
    tau: float = 0.0,
) -> dict[str, Any]:
    """F16: Ask a clarifying question only if Safer vs Higher Upside differs by > 30% of spend."""
    safer = build_plan(
        creator_records=creator_records,
        rising_topics=rising_topics,
        budget=budget,
        strategy="Safer",
        tau=tau,
    )["optimization"]
    upside = build_plan(
        creator_records=creator_records,
        rising_topics=rising_topics,
        budget=budget,
        strategy="Higher Upside",
        tau=tau,
    )["optimization"]

    s_map = {it.code: it.amount for it in safer.items}
    u_map = {it.code: it.amount for it in upside.items}
    all_codes = set(s_map) | set(u_map)
    diff_spend = sum(abs(s_map.get(c, 0) - u_map.get(c, 0)) for c in all_codes) / 2.0
    diff_share = diff_spend / max(1, budget)

    if diff_share > 0.30:
        return {
            "ask_question": True,
            "diff_share": round(diff_share, 3),
            "question": "Do you prefer lower-risk creators with tighter prediction intervals (Safer), or higher-upside creators (Higher Upside)?",
        }
    return {
        "ask_question": False,
        "diff_share": round(diff_share, 3),
        "question": None,
    }
