"""Campaign Auditor agent: rule checks and robust z-score trust signals."""

from __future__ import annotations

import numpy as np

from backend.agents.schema import AgentMessage, EvidenceItem


def robust_z_score(value: float, series: list[float] | np.ndarray) -> float:
    """Compute modified z-score using median and MAD."""
    arr = np.asarray(series, dtype=float)
    if arr.size == 0:
        return 0.0
    med = float(np.median(arr))
    mad = float(np.median(np.abs(arr - med)))
    if mad < 1e-9:
        return 0.0
    return 0.6745 * (value - med) / mad


def evaluate_campaign_auditor(
    run_id: str,
    as_of_date: str,
    creator_records: list[dict],
    budget: int,
    concentration_cap_pct: float = 0.30,
) -> list[AgentMessage]:
    """Run trust (robust z-score) and rule checks; flags mean 'check', never an accusation."""
    messages: list[AgentMessage] = []
    cap_amount = int(budget * concentration_cap_pct)

    like_ratios = [float(r.get("like_ratio", 0.02)) for r in creator_records if r.get("like_ratio") is not None]

    for rec in creator_records:
        code = rec["code"]
        price = int(rec.get("sim_price", 0))
        spike_z = float(rec.get("view_spike_z", 0.0))
        like_ratio = float(rec.get("like_ratio", 0.02))
        like_z = abs(robust_z_score(like_ratio, like_ratios)) if like_ratios else 0.0
        hist_count = int(rec.get("history_count", 10))
        p10, p50, p90 = int(rec["p10"]), int(rec["p50"]), int(rec["p90"])
        width_ratio = (p90 - p10) / max(1, p50)

        flags: list[str] = []
        evidence: list[EvidenceItem] = []
        severity = "low"
        verdict = "support"

        if spike_z >= 4.5 or like_z >= 4.5:
            verdict = "oppose"
            severity = "high"
            flags.append("extreme view spike or unusual like-to-view ratio (check before spending)")
            evidence.append(EvidenceItem(metric="view_spike_z", value=round(spike_z, 2), source="robust_z"))
            evidence.append(EvidenceItem(metric="like_ratio_z", value=round(like_z, 2), source="robust_z"))
        elif spike_z >= 3.0 or like_z >= 3.0 or hist_count < 3:
            verdict = "caution"
            severity = "medium"
            flags.append("moderate anomaly or limited history (check first)")
            evidence.append(EvidenceItem(metric="view_spike_z", value=round(spike_z, 2), source="robust_z"))
            evidence.append(EvidenceItem(metric="history_count", value=hist_count, source="history_window"))

        if width_ratio > 2.5 and severity != "high":
            verdict = "caution"
            severity = "medium"
            flags.append("wide 80% prediction interval")
            evidence.append(EvidenceItem(metric="interval_width_ratio", value=round(width_ratio, 2), source="conformal_80pct"))

        if price > cap_amount:
            flags.append(f"single-post price exceeds {int(concentration_cap_pct * 100)}% budget cap")
            evidence.append(EvidenceItem(metric="sim_price", value=price, source="simulated_pricing"))
            if verdict == "support":
                verdict = "caution"
                severity = "medium"

        if not flags:
            evidence.append(EvidenceItem(metric="audit_status", value="pass", source="auditor_rules"))
            msg = f"{code} passed auditor checks (no concentration or anomaly flags)."
        else:
            msg = f"{code} flagged to check: {'; '.join(flags)}."

        messages.append(
            AgentMessage(
                agent="campaign_auditor",
                run_id=run_id,
                creator_code=code,
                verdict=verdict,
                severity=severity,
                evidence=evidence,
                as_of_date=as_of_date,
                message=msg,
            )
        )
    return messages
