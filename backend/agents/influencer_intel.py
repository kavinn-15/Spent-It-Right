"""Influencer Intel agent: relevance, LightGBM predictions, intervals, and reliability."""

from __future__ import annotations

from backend.agents.schema import AgentMessage, EvidenceItem


def evaluate_influencer_intel(
    run_id: str,
    as_of_date: str,
    creator_records: list[dict],
    tau: float,
) -> list[AgentMessage]:
    """Produce Influencer Intel findings for each candidate creator."""
    messages: list[AgentMessage] = []

    for rec in creator_records:
        code = rec["code"]
        p10 = int(rec["p10"])
        p50 = int(rec["p50"])
        p90 = int(rec["p90"])
        rel = float(rec.get("relevance", 0.0))
        hist_count = int(rec.get("history_count", 10))
        width_ratio = (p90 - p10) / max(1, p50)

        if hist_count < 3:
            verdict = "caution"
            severity = "medium"
            msg = f"{code} has insufficient history ({hist_count} eligible videos < 3)."
        elif rel < tau:
            verdict = "oppose"
            severity = "medium"
            msg = f"{code} is below content relevance threshold ({rel:.2f} < {tau:.2f})."
        elif width_ratio > 2.5:
            verdict = "caution"
            severity = "medium"
            msg = f"{code} has a strong median ({p50:,} views) but wide 80% interval ({p10:,} to {p90:,})."
        else:
            verdict = "support"
            severity = "low"
            msg = f"{code} is relevant ({rel:.2f}) with predicted median {p50:,} views ({p10:,} to {p90:,})."

        messages.append(
            AgentMessage(
                agent="influencer_intel",
                run_id=run_id,
                creator_code=code,
                verdict=verdict,
                severity=severity,
                evidence=[
                    EvidenceItem(metric="p50_views", value=p50, source="lightgbm_quantile"),
                    EvidenceItem(metric="interval_width_ratio", value=round(width_ratio, 2), source="conformal_80pct"),
                    EvidenceItem(metric="relevance", value=round(rel, 3), source="minilm_cosine"),
                ],
                as_of_date=as_of_date,
                message=msg,
            )
        )
    return messages
