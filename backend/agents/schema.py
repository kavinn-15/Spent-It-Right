"""Shared agent message schema matching Blueprint v1.2 Section 6."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Literal


@dataclass(frozen=True)
class EvidenceItem:
    metric: str
    value: str | int | float
    source: str


@dataclass(frozen=True)
class AgentMessage:
    agent: Literal["trend_scout", "influencer_intel", "campaign_auditor"]
    run_id: str
    creator_code: str | None
    verdict: Literal["support", "caution", "oppose"]
    severity: Literal["low", "medium", "high"]
    evidence: list[EvidenceItem]
    as_of_date: str
    message: str

    def to_dict(self) -> dict:
        return asdict(self)
