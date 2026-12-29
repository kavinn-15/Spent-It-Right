"""Deterministic conflict resolution rules (Blueprint v1.2 Section 7)."""

from __future__ import annotations

from dataclasses import dataclass

from backend.agents.schema import AgentMessage


@dataclass(frozen=True)
class ConflictDecision:
    creator_code: str
    rule_name: str
    decision: str  # "exclude" | "check_first" | "pilot" | "rank_lower" | "apply_cap" | "include_with_warning" | "refuse_override" | "allow"
    bucket: str  # "Spend Now" | "Check First" | "Excluded"
    excluded: bool
    release_condition: str | None
    reason: str


def resolve_creator_conflict(
    creator_code: str,
    messages: list[AgentMessage],
    *,
    price: int,
    budget: int,
    concentration_cap_pct: float = 0.30,
    relevance: float = 1.0,
    tau: float = 0.0,
    p10: int = 0,
    p50: int = 0,
    p90: int = 0,
    trend: float = 0.0,
    user_override: str | None = None,  # "include" | "exclude" | None
) -> ConflictDecision:
    """Resolve agent disagreements in strict authority order."""
    cap_amount = int(budget * concentration_cap_pct)
    auditor_msgs = [m for m in messages if m.creator_code == creator_code and m.agent == "campaign_auditor"]
    intel_msgs = [m for m in messages if m.creator_code == creator_code and m.agent == "influencer_intel"]

    has_high_risk = any(m.severity == "high" and m.verdict == "oppose" for m in auditor_msgs)
    has_medium_flag = any(m.severity == "medium" and m.verdict == "caution" for m in auditor_msgs)
    width_ratio = (p90 - p10) / max(1, p50)
    wide_interval = width_ratio > 2.5

    # Authority 1 & 2: Hard budget cap vs User override
    if user_override == "exclude":
        return ConflictDecision(
            creator_code=creator_code,
            rule_name="user_exclude",
            decision="exclude",
            bucket="Excluded",
            excluded=True,
            release_condition=None,
            reason=f"User excluded {creator_code}.",
        )

    if user_override == "include":
        if price > cap_amount or price > budget:
            return ConflictDecision(
                creator_code=creator_code,
                rule_name="override_breaks_budget",
                decision="refuse_override",
                bucket="Excluded",
                excluded=True,
                release_condition=None,
                reason=f"Override for {creator_code} exceeds budget/concentration cap ({price:,} > {cap_amount:,}).",
            )
        return ConflictDecision(
            creator_code=creator_code,
            rule_name="user_overrides_verdict",
            decision="include_with_warning",
            bucket="Check First" if (has_high_risk or has_medium_flag or wide_interval) else "Spend Now",
            excluded=False,
            release_condition="User override accepted; review flagged metrics before release." if (has_high_risk or has_medium_flag) else None,
            reason=f"User overrode AI verdict to include {creator_code}; warning retained.",
        )

    # Authority 3: Risk rules
    if has_high_risk:
        return ConflictDecision(
            creator_code=creator_code,
            rule_name="rising_topic_high_risk" if trend > 0 else "high_risk_flag",
            decision="exclude",
            bucket="Excluded",
            excluded=True,
            release_condition=None,
            reason=f"Excluded {creator_code} due to high-severity auditor flag (check view spikes/like ratio).",
        )

    if price > cap_amount:
        return ConflictDecision(
            creator_code=creator_code,
            rule_name="concentration_cap",
            decision="apply_cap",
            bucket="Excluded",
            excluded=True,
            release_condition=None,
            reason=f"{creator_code} single-post price ({price:,}) exceeds {int(concentration_cap_pct*100)}% cap ({cap_amount:,}).",
        )

    if relevance < tau:
        return ConflictDecision(
            creator_code=creator_code,
            rule_name="relevance_filter",
            decision="exclude",
            bucket="Excluded",
            excluded=True,
            release_condition=None,
            reason=f"{creator_code} relevance ({relevance:.2f}) is below threshold tau ({tau:.2f}).",
        )

    if wide_interval:
        return ConflictDecision(
            creator_code=creator_code,
            rule_name="strong_prediction_wide_interval",
            decision="pilot",
            bucket="Check First",
            excluded=False,
            release_condition=f"Pilot 1 post: release reserve only if first post reaches predicted median ({p50:,} views).",
            reason=f"{creator_code} placed in Pilot / Check First due to wide 80% interval ({p10:,} to {p90:,}).",
        )

    if has_medium_flag:
        return ConflictDecision(
            creator_code=creator_code,
            rule_name="strong_prediction_medium_flag",
            decision="check_first",
            bucket="Check First",
            excluded=False,
            release_condition="Complete auditor check (limited history or moderate anomaly) before releasing spend.",
            reason=f"{creator_code} placed in Check First with capped spend due to medium-severity flag.",
        )

    # High relevance, weak prediction -> rank lower, keep as alternative
    is_weak = any("weak" in m.message.lower() for m in intel_msgs) or p50 < 5_000
    if relevance >= tau and is_weak:
        return ConflictDecision(
            creator_code=creator_code,
            rule_name="high_relevance_weak_prediction",
            decision="rank_lower",
            bucket="Spend Now",
            excluded=False,
            release_condition=None,
            reason=f"{creator_code} has high relevance but lower predicted views; ranked lower as alternative.",
        )

    return ConflictDecision(
        creator_code=creator_code,
        rule_name="approved_candidate",
        decision="allow",
        bucket="Spend Now",
        excluded=False,
        release_condition=None,
        reason=f"{creator_code} cleared all checks for Spend Now.",
    )
