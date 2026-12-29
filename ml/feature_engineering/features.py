"""Shared planning-time feature builder for training and serving (no target-video leakage)."""

from __future__ import annotations

import numpy as np
import pandas as pd

MIN_HISTORY_COUNT = 3
MAX_HISTORY_COUNT = 10
HISTORY_GAP_DAYS = 30


def compute_creator_history_features(
    history_df: pd.DataFrame,
    past_subs: float | int | None,
    video_embeddings: dict[str, np.ndarray] | None = None,
    emb_dim: int = 384,
) -> dict | None:
    """Compute planning-time features from a creator's eligible past videos only.

    `history_df` MUST already be filtered to `upload_date <= target_date - 30 days`.
    Returns None if fewer than MIN_HISTORY_COUNT (3) eligible videos exist.
    """
    if len(history_df) < MIN_HISTORY_COUNT:
        return None

    recent = history_df.sort_values("upload_date").tail(MAX_HISTORY_COUNT)
    views = recent["view_count"].to_numpy(dtype=float)
    log_views = np.log1p(np.maximum(0.0, views))

    median_views = float(np.median(views))
    mean_views = float(np.mean(views))
    spread_log_views = float(np.std(log_views))

    likes = recent["like_count"].to_numpy(dtype=float)
    valid_likes = (~np.isnan(likes)) & (views > 0)
    if np.any(valid_likes):
        past_like_ratio = float(np.median(likes[valid_likes] / views[valid_likes]))
        median_past_likes = float(np.median(likes[valid_likes]))
    else:
        past_like_ratio = 0.0
        median_past_likes = 0.0

    cats = recent["categories"].dropna().astype(str)
    top_category = str(cats.mode().iloc[0]) if not cats.empty else "Unknown"

    if video_embeddings is not None:
        vecs = [
            video_embeddings[did]
            for did in recent["display_id"].astype(str)
            if did in video_embeddings
        ]
        mean_emb = np.mean(vecs, axis=0) if vecs else np.zeros(emb_dim, dtype=np.float32)
    else:
        mean_emb = np.zeros(emb_dim, dtype=np.float32)

    return {
        "past_subs": float(past_subs) if past_subs is not None and not np.isnan(past_subs) else -1.0,
        "median_past_views": median_views,
        "mean_past_views": mean_views,
        "past_like_ratio": past_like_ratio,
        "median_past_likes": median_past_likes,
        "spread_log_views": spread_log_views,
        "history_count": int(len(recent)),
        "top_past_category": top_category,
        "mean_embedding": mean_emb,
    }


def video_text_for_embedding(row: pd.Series | dict) -> str:
    """Format title, tags, and truncated description for MiniLM embedding."""
    title = str(row.get("title") or "").strip()
    tags = str(row.get("tags") or "").strip()
    desc = str(row.get("description") or "")[:200].strip()
    return f"{title}. Tags: {tags}. {desc}".strip()
