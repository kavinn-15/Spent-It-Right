"""Phase 3: Target sampling, MiniLM embeddings (cached), and chronological temporal splits."""

from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sentence_transformers import SentenceTransformer

from ml.feature_engineering.features import (
    HISTORY_GAP_DAYS,
    MIN_HISTORY_COUNT,
    compute_creator_history_features,
    video_text_for_embedding,
)

SEED = 42
SIM_DATE = pd.Timestamp("2019-08-01")
TARGET_SAMPLE_SIZE = 25_000
PROCESSED_DIR = Path("data/processed")
MODEL_DIR = Path("ml/saved_models/v0.1.0")


def build_features_and_splits() -> None:
    videos = pd.read_parquet(PROCESSED_DIR / "videos.parquet")
    videos = videos[videos["upload_date"] < SIM_DATE].copy()
    videos = videos.sort_values(["code", "upload_date", "display_id"]).reset_index(drop=True)

    # Identify eligible target videos (>= 3 prior videos at least 30 days earlier)
    eligible_indices: list[int] = []
    for code, grp in videos.groupby("code", sort=False):
        dates = grp["upload_date"].to_numpy()
        idxs = grp.index.to_numpy()
        for i in range(len(grp)):
            cutoff = dates[i] - np.timedelta64(HISTORY_GAP_DAYS, "D")
            hist_cnt = int(np.searchsorted(dates[:i], cutoff, side="right"))
            if hist_cnt >= MIN_HISTORY_COUNT:
                eligible_indices.append(int(idxs[i]))

    print(f"Total eligible target videos before {SIM_DATE.date()}: {len(eligible_indices):,}")
    rng = np.random.default_rng(SEED)
    n_sample = min(TARGET_SAMPLE_SIZE, len(eligible_indices))
    sampled_idx = np.sort(rng.choice(eligible_indices, size=n_sample, replace=False))
    target_df = videos.loc[sampled_idx].copy()
    print(f"Sampled target videos: {len(target_df):,}")

    # Collect only the unique videos needed for history of sampled targets + creator embeddings
    needed_ids: set[str] = set()
    grouped = {code: grp.reset_index(drop=True) for code, grp in videos.groupby("code", sort=False)}
    for code, grp in grouped.items():
        needed_ids.update(grp.tail(10)["display_id"].astype(str))

    for rec in target_df.to_dict("records"):
        grp = grouped[rec["code"]]
        cutoff = rec["upload_date"] - pd.Timedelta(days=HISTORY_GAP_DAYS)
        hist = grp[grp["upload_date"] <= cutoff].tail(10)
        needed_ids.update(hist["display_id"].astype(str))

    to_embed_df = videos[videos["display_id"].astype(str).isin(needed_ids)].drop_duplicates("display_id")
    emb_cache_path = PROCESSED_DIR / "video_embeddings.parquet"

    if emb_cache_path.exists():
        emb_df = pd.read_parquet(emb_cache_path)
        existing_ids = set(emb_df["display_id"].astype(str))
    else:
        emb_df = pd.DataFrame(columns=["display_id", "embedding"])
        existing_ids = set()

    missing_df = to_embed_df[~to_embed_df["display_id"].astype(str).isin(existing_ids)].copy()
    if not missing_df.empty:
        est_sec = max(5, int(len(missing_df) / 400))
        print(f"Embedding {len(missing_df):,} unique videos with all-MiniLM-L6-v2 (max_seq_length=64, estimated ~{est_sec}s on CPU)...")
        t0 = time.time()
        model = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")
        model.max_seq_length = 64
        texts = [video_text_for_embedding(r) for r in missing_df.to_dict("records")]
        ids_list = missing_df["display_id"].astype(str).tolist()
        chunk_sz = 20_000
        for start in range(0, len(texts), chunk_sz):
            end = min(len(texts), start + chunk_sz)
            vecs = model.encode(texts[start:end], batch_size=256, show_progress_bar=False, normalize_embeddings=True)
            chunk_df = pd.DataFrame(
                {
                    "display_id": ids_list[start:end],
                    "embedding": [v.astype(np.float32).tolist() for v in vecs],
                }
            )
            emb_df = pd.concat([emb_df, chunk_df], ignore_index=True).drop_duplicates("display_id")
            emb_df.to_parquet(emb_cache_path, index=False)
            print(f"  Embedded {end:,}/{len(texts):,} ({time.time() - t0:.1f}s elapsed)")
        print(f"Cached {len(emb_df):,} embeddings in {time.time() - t0:.1f}s")

    emb_map = {
        did: np.asarray(vec, dtype=np.float32)
        for did, vec in zip(emb_df["display_id"].astype(str), emb_df["embedding"])
    }

    # Build feature rows strictly from past history
    rows: list[dict] = []
    grouped = {code: grp.reset_index(drop=True) for code, grp in videos.groupby("code", sort=False)}
    for rec in target_df.to_dict("records"):
        code = rec["code"]
        t_date = rec["upload_date"]
        cutoff = t_date - pd.Timedelta(days=HISTORY_GAP_DAYS)
        grp = grouped[code]
        hist = grp[grp["upload_date"] <= cutoff]
        feats = compute_creator_history_features(hist, rec.get("past_subs"), video_embeddings=emb_map)
        if feats is None:
            continue

        emb_vec = feats.pop("mean_embedding")
        row = {
            "display_id": rec["display_id"],
            "code": code,
            "upload_date": t_date,
            "view_count": float(rec["view_count"]),
            "like_count": float(rec["like_count"]) if pd.notna(rec["like_count"]) else np.nan,
            **feats,
        }
        for j in range(len(emb_vec)):
            row[f"emb_{j}"] = float(emb_vec[j])
        rows.append(row)

    feat_df = pd.DataFrame(rows).sort_values("upload_date").reset_index(drop=True)

    # Chronological 4-way split: 60% train, 15% val, 10% cal, 15% test
    n = len(feat_df)
    i1 = int(n * 0.60)
    i2 = int(n * 0.75)
    i3 = int(n * 0.85)

    d1 = feat_df.loc[i1, "upload_date"]
    d2 = feat_df.loc[i2, "upload_date"]
    d3 = feat_df.loc[i3, "upload_date"]

    split = np.where(
        feat_df["upload_date"] < d1,
        "train",
        np.where(
            feat_df["upload_date"] < d2,
            "val",
            np.where(feat_df["upload_date"] < d3, "cal", "test"),
        ),
    )
    feat_df["split"] = split
    feat_df.to_parquet(PROCESSED_DIR / "features.parquet", index=False)

    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    split_cfg = {
        "seed": SEED,
        "sim_date": str(SIM_DATE.date()),
        "total_rows": int(n),
        "boundaries": {
            "train_end": str(d1),
            "val_end": str(d2),
            "cal_end": str(d3),
        },
        "counts": {k: int(v) for k, v in feat_df["split"].value_counts().items()},
    }
    (MODEL_DIR / "split_config.json").write_text(json.dumps(split_cfg, indent=2), encoding="utf-8")
    print("Split counts:", split_cfg["counts"])


if __name__ == "__main__":
    build_features_and_splits()
