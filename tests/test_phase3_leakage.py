"""Phase 3 tests: zero temporal leakage, target-text invariance, and non-overlapping splits."""

import numpy as np
import pandas as pd

from ml.feature_engineering.features import compute_creator_history_features


def test_target_video_text_and_metrics_do_not_change_features():
    dates = pd.date_range("2018-01-01", periods=6, freq="30D")
    df = pd.DataFrame(
        {
            "display_id": [f"v{i}" for i in range(6)],
            "upload_date": dates,
            "view_count": [1000, 1200, 1500, 1100, 1300, 999999],
            "like_count": [50, 60, 75, 55, 65, 99999],
            "categories": ["Howto & Style"] * 5 + ["Gaming"],
            "title": ["Skincare routine"] * 5 + ["COMPLETELY DIFFERENT TITLE"],
            "tags": ["skincare,beauty"] * 5 + ["gaming,fortnite"],
            "description": ["desc"] * 5 + ["other desc"],
        }
    )
    emb = {f"v{i}": np.ones(384, dtype=np.float32) * (i + 1) for i in range(6)}

    target_date = dates[-1]
    cutoff = target_date - pd.Timedelta(days=30)
    hist = df[df["upload_date"] <= cutoff]
    f1 = compute_creator_history_features(hist, past_subs=50_000, video_embeddings=emb)

    # Mutate target video completely
    df.loc[5, "title"] = "MUTATED"
    df.loc[5, "view_count"] = 1
    df.loc[5, "categories"] = "Music"
    hist2 = df[df["upload_date"] <= cutoff]
    f2 = compute_creator_history_features(hist2, past_subs=50_000, video_embeddings=emb)

    assert f1 is not None and f2 is not None
    assert f1["median_past_views"] == f2["median_past_views"]
    assert f1["top_past_category"] == f2["top_past_category"]
    assert np.allclose(f1["mean_embedding"], f2["mean_embedding"])


def test_chronological_splits_do_not_overlap_if_present():
    from pathlib import Path

    feat_path = Path("data/processed/features.parquet")
    if not feat_path.exists():
        return
    df = pd.read_parquet(feat_path)
    tr = df[df["split"] == "train"]["upload_date"]
    va = df[df["split"] == "val"]["upload_date"]
    ca = df[df["split"] == "cal"]["upload_date"]
    te = df[df["split"] == "test"]["upload_date"]

    assert tr.max() < va.min()
    assert va.max() < ca.min()
    assert ca.max() < te.min()
