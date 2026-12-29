"""Trend Scout agent: rising historical topics and creator trend scores."""

from __future__ import annotations

from backend.agents.schema import AgentMessage, EvidenceItem


def evaluate_trend_scout(
    run_id: str,
    as_of_date: str,
    creator_trends: dict[str, dict],
    rising_topics: list[dict],
) -> list[AgentMessage]:
    """Generate Trend Scout findings labelled 'historical, as of [date]'."""
    messages: list[AgentMessage] = []

    if rising_topics:
        top = rising_topics[0]
        messages.append(
            AgentMessage(
                agent="trend_scout",
                run_id=run_id,
                creator_code=None,
                verdict="support",
                severity="low",
                evidence=[
                    EvidenceItem(
                        metric="rising_topic_ratio",
                        value=round(float(top.get("ratio", 1.25)), 2),
                        source=f"8w_window_before_{as_of_date}",
                    ),
                    EvidenceItem(
                        metric="recent_video_count",
                        value=int(top.get("recent_count", 30)),
                        source=f"8w_window_before_{as_of_date}",
                    ),
                ],
                as_of_date=as_of_date,
                message=(
                    f"Historical, as of {as_of_date}: topic '{top.get('topic', '')}' "
                    f"rose {top.get('ratio', 1.25):.2f}x ({top.get('recent_count', 0)} recent videos)."
                ),
            )
        )

    for code, info in creator_trends.items():
        score = float(info.get("trend", 0.0))
        matched_topics = info.get("topics", [])
        if score > 0.0:
            messages.append(
                AgentMessage(
                    agent="trend_scout",
                    run_id=run_id,
                    creator_code=code,
                    verdict="support",
                    severity="low",
                    evidence=[
                        EvidenceItem(
                            metric="trend_share",
                            value=round(score, 3),
                            source=f"last_10_videos_before_{as_of_date}",
                        )
                    ],
                    as_of_date=as_of_date,
                    message=(
                        f"Historical, as of {as_of_date}: {code} has {score * 100:.0f}% of last 10 videos "
                        f"on rising topics ({', '.join(matched_topics[:3]) or 'general'})."
                    ),
                )
            )
    return messages
