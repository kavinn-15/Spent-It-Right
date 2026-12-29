"""Phase 4: Train LightGBM quantile models, tune on val, calibrate, evaluate once on test."""

from __future__ import annotations

import hashlib
import json
import math
import pickle
import re
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.decomposition import PCA

from backend.agents.campaign_auditor import robust_z_score
from backend.optimizer.pricing import compute_simulated_prices
from ml.feature_engineering.features import (
    HISTORY_GAP_DAYS,
    MIN_HISTORY_COUNT,
    compute_creator_history_features,
)

SEED = 42
N_TRIALS = 35
PCA_DIMS = 16
SIM_DATE = pd.Timestamp("2019-08-01")
PROCESSED_DIR = Path("data/processed")
MODEL_DIR = Path("ml/saved_models/v0.1.0")

BASE_NUM_COLS = [
    "past_subs",
    "median_past_views",
    "mean_past_views",
    "past_like_ratio",
    "spread_log_views",
    "history_count",
    "cat_code",
]


def _pinball_loss(y_true: np.ndarray, y_pred: np.ndarray, alpha: float) -> float:
    diff = y_true - y_pred
    return float(np.mean(np.maximum(alpha * diff, (alpha - 1.0) * diff)))


def _eval_metrics(y_true_views: np.ndarray, p10: np.ndarray, p50: np.ndarray, p90: np.ndarray) -> dict:
    mae = float(np.mean(np.abs(y_true_views - p50)))
    rmse = float(np.sqrt(np.mean((y_true_views - p50) ** 2)))
    log_err = float(np.mean(np.abs(np.log1p(y_true_views) - np.log1p(np.maximum(0.0, p50)))))
    cov = float(np.mean((y_true_views >= p10) & (y_true_views <= p90)))
    width = float(np.mean(p90 - p10))
    return {
        "mae": round(mae, 2),
        "rmse": round(rmse, 2),
        "log_mae": round(log_err, 4),
        "coverage_80": round(cov, 4),
        "mean_width": round(width, 2),
        "n": int(len(y_true_views)),
    }


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def _export_minilm_onnx(out_dir: Path) -> bool:
    """Export sentence-transformers/all-MiniLM-L6-v2 to ONNX + tokenizer.json for Render."""
    try:
        import torch
        from transformers import AutoModel, AutoTokenizer

        model_name = "sentence-transformers/all-MiniLM-L6-v2"
        tok = AutoTokenizer.from_pretrained(model_name)
        mdl = AutoModel.from_pretrained(model_name)
        mdl.eval()

        dummy = tok("skincare campaign", return_tensors="pt", padding=True, truncation=True, max_length=128)
        onnx_path = out_dir / "minilm.onnx"
        torch.onnx.export(
            mdl,
            (dummy["input_ids"], dummy["attention_mask"]),
            str(onnx_path),
            input_names=["input_ids", "attention_mask"],
            output_names=["last_hidden_state"],
            dynamic_axes={
                "input_ids": {0: "batch", 1: "seq"},
                "attention_mask": {0: "batch", 1: "seq"},
                "last_hidden_state": {0: "batch", 1: "seq"},
            },
            opset_version=14,
        )
        tok.save_pretrained(str(out_dir / "tokenizer"))
        print(f"Exported MiniLM ONNX to {onnx_path}")
        return True
    except Exception as exc:
        print(f"ONNX export skipped/failed: {exc}")
        return False


def _compute_rising_topics_and_creator_trends(videos_before_sim: pd.DataFrame) -> tuple[list[dict], dict[str, tuple[float, list[str]]]]:
    """Compute rising topics (8w before SIM_DATE vs prior 8w, >=30 recent videos) and creator trend[i]."""
    recent_start = SIM_DATE - pd.Timedelta(weeks=8)
    prev_start = recent_start - pd.Timedelta(weeks=8)

    recent_df = videos_before_sim[(videos_before_sim["upload_date"] >= recent_start) & (videos_before_sim["upload_date"] < SIM_DATE)]
    prev_df = videos_before_sim[(videos_before_sim["upload_date"] >= prev_start) & (videos_before_sim["upload_date"] < recent_start)]

    def count_tags(df: pd.DataFrame) -> dict[str, int]:
        counts: dict[str, int] = {}
        for raw in df["tags"].dropna().astype(str):
            seen_in_vid = set()
            for tok in re.split(r"[,|;]+", raw.lower()):
                t = tok.strip().strip('"').strip("'")
                if len(t) >= 3 and t not in seen_in_vid:
                    seen_in_vid.add(t)
                    counts[t] = counts.get(t, 0) + 1
        return counts

    r_cnt = count_tags(recent_df)
    p_cnt = count_tags(prev_df)

    rising: list[dict] = []
    for topic, rc in r_cnt.items():
        if rc < 30:
            continue
        pc = p_cnt.get(topic, 0)
        ratio = rc / max(1, pc)
        if ratio >= 1.25:
            rising.append(
                {
                    "topic": topic,
                    "recent_count": int(rc),
                    "prev_count": int(pc),
                    "ratio": round(float(ratio), 3),
                    "window": f"{recent_start.date()} to {SIM_DATE.date()}",
                    "label": f"historical, as of {SIM_DATE.date()}",
                }
            )
    rising.sort(key=lambda x: (-x["ratio"], -x["recent_count"]))
    rising_set = {r["topic"] for r in rising[:200]}

    creator_trends: dict[str, tuple[float, list[str]]] = {}
    for code, grp in videos_before_sim.groupby("code", sort=False):
        last10 = grp.sort_values("upload_date").tail(10)
        hits = 0
        matched: set[str] = set()
        for raw in last10["tags"].dropna().astype(str):
            vid_tags = {t.strip().strip('"').strip("'") for t in re.split(r"[,|;]+", raw.lower())}
            overlap = vid_tags & rising_set
            if overlap:
                hits += 1
                matched.update(overlap)
        share = hits / max(1, len(last10))
        creator_trends[str(code)] = (float(share), sorted(matched)[:5])

    return rising[:50], creator_trends


def train_and_evaluate() -> None:
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    feat_df = pd.read_parquet(PROCESSED_DIR / "features.parquet")

    emb_cols = [c for c in feat_df.columns if c.startswith("emb_")]
    train_df = feat_df[feat_df["split"] == "train"].copy()
    val_df = feat_df[feat_df["split"] == "val"].copy()
    cal_df = feat_df[feat_df["split"] == "cal"].copy()
    test_df = feat_df[feat_df["split"] == "test"].copy()

    # Fit PCA and category encoding on TRAIN ONLY
    pca = PCA(n_components=PCA_DIMS, random_state=SEED)
    pca.fit(train_df[emb_cols].to_numpy(dtype=np.float32))
    cats = sorted(train_df["top_past_category"].dropna().astype(str).unique().tolist())
    cat_map = {c: i for i, c in enumerate(cats)}

    def make_X(df: pd.DataFrame) -> np.ndarray:
        cat_code = df["top_past_category"].astype(str).map(cat_map).fillna(-1).to_numpy(dtype=float)[:, None]
        num = df[
            ["past_subs", "median_past_views", "mean_past_views", "past_like_ratio", "spread_log_views", "history_count"]
        ].to_numpy(dtype=float)
        pca_feats = pca.transform(df[emb_cols].to_numpy(dtype=np.float32))
        return np.hstack([num, cat_code, pca_feats])

    X_train = make_X(train_df)
    X_val = make_X(val_df)
    X_cal = make_X(cal_df)
    X_test = make_X(test_df)

    y_train = np.log1p(train_df["view_count"].to_numpy(dtype=float)) - np.log1p(train_df["median_past_views"].to_numpy(dtype=float))
    y_val = np.log1p(val_df["view_count"].to_numpy(dtype=float)) - np.log1p(val_df["median_past_views"].to_numpy(dtype=float))
    y_cal = np.log1p(cal_df["view_count"].to_numpy(dtype=float)) - np.log1p(cal_df["median_past_views"].to_numpy(dtype=float))
    y_test_views = test_df["view_count"].to_numpy(dtype=float)

    # Random search (35 trials) on validation split only
    rng = np.random.default_rng(SEED)
    trials: list[dict] = []
    best_params: dict | None = None
    best_val_loss = float("inf")

    for t in range(N_TRIALS):
        params = {
            "objective": "quantile",
            "alpha": 0.5,
            "num_leaves": int(rng.choice([15, 31, 63, 95])),
            "min_data_in_leaf": int(rng.choice([20, 40, 80, 120])),
            "learning_rate": float(rng.choice([0.02, 0.03, 0.05, 0.08])),
            "feature_fraction": float(rng.choice([0.6, 0.8, 1.0])),
            "bagging_fraction": float(rng.choice([0.7, 0.85, 1.0])),
            "bagging_freq": 1,
            "lambda_l2": float(rng.choice([0.0, 1.0, 5.0, 10.0])),
            "seed": SEED,
            "verbose": -1,
        }
        dtrain = lgb.Dataset(X_train, label=y_train)
        dval = lgb.Dataset(X_val, label=y_val, reference=dtrain)
        booster = lgb.train(
            params,
            dtrain,
            num_boost_round=400,
            valid_sets=[dval],
            callbacks=[lgb.early_stopping(30, verbose=False)],
        )
        preds_val = booster.predict(X_val)
        loss = float(np.mean(np.abs(y_val - preds_val)))
        trials.append({"trial": t, "params": params, "val_log_mae": round(loss, 5), "best_iter": booster.best_iteration})
        if loss < best_val_loss:
            best_val_loss = loss
            best_params = params

    assert best_params is not None
    (MODEL_DIR / "trials.json").write_text(json.dumps({"seed": SEED, "trials": trials}, indent=2), encoding="utf-8")

    # Fit q10, q50, q90 using best_params
    models: dict[float, lgb.Booster] = {}
    for alpha in (0.1, 0.5, 0.9):
        p = {**best_params, "alpha": alpha}
        dtrain = lgb.Dataset(X_train, label=y_train)
        dval = lgb.Dataset(X_val, label=y_val, reference=dtrain)
        models[alpha] = lgb.train(
            p,
            dtrain,
            num_boost_round=500,
            valid_sets=[dval],
            callbacks=[lgb.early_stopping(30, verbose=False)],
        )
        models[alpha].save_model(str(MODEL_DIR / f"views_q{int(alpha * 100)}.txt"))

    # Conformal calibration on CAL ONLY
    cal_q10 = models[0.1].predict(X_cal)
    cal_q50 = models[0.5].predict(X_cal)
    cal_q90 = models[0.9].predict(X_cal)
    cal_sorted = np.sort(np.vstack([cal_q10, cal_q50, cal_q90]).T, axis=1)
    scores = np.maximum(cal_sorted[:, 0] - y_cal, y_cal - cal_sorted[:, 2])
    n_cal = len(scores)
    q_idx = min(n_cal - 1, max(0, int(math.ceil((n_cal + 1) * 0.80)) - 1))
    Q_offset = float(np.sort(scores)[q_idx])

    cal_residuals = np.abs(y_cal - cal_sorted[:, 1])
    (MODEL_DIR / "calibration.json").write_text(
        json.dumps(
            {
                "q_offset": Q_offset,
                "n_cal": n_cal,
                "residuals_sample": [round(float(x), 5) for x in cal_residuals[:1000]],
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    # Separate Likes median model (skipping missing likes)
    tr_l = train_df["like_count"].notna() & (train_df["median_past_likes"] > 0)
    va_l = val_df["like_count"].notna() & (val_df["median_past_likes"] > 0)
    y_train_likes = np.log1p(train_df.loc[tr_l, "like_count"].to_numpy(dtype=float)) - np.log1p(train_df.loc[tr_l, "median_past_likes"].to_numpy(dtype=float))
    y_val_likes = np.log1p(val_df.loc[va_l, "like_count"].to_numpy(dtype=float)) - np.log1p(val_df.loc[va_l, "median_past_likes"].to_numpy(dtype=float))
    likes_model = lgb.train(
        {**best_params, "alpha": 0.5},
        lgb.Dataset(X_train[tr_l.to_numpy()], label=y_train_likes),
        num_boost_round=400,
        valid_sets=[lgb.Dataset(X_val[va_l.to_numpy()], label=y_val_likes)],
        callbacks=[lgb.early_stopping(30, verbose=False)],
    )
    likes_model.save_model(str(MODEL_DIR / "likes_q50.txt"))

    # Evaluate TEST ONCE
    t_q10 = models[0.1].predict(X_test) - Q_offset
    t_q50 = models[0.5].predict(X_test)
    t_q90 = models[0.9].predict(X_test) + Q_offset
    t_sorted = np.sort(np.vstack([t_q10, t_q50, t_q90]).T, axis=1)

    base_log = np.log1p(test_df["median_past_views"].to_numpy(dtype=float))
    pred_p10 = np.expm1(t_sorted[:, 0] + base_log)
    pred_p50 = np.expm1(t_sorted[:, 1] + base_log)
    pred_p90 = np.expm1(t_sorted[:, 2] + base_log)

    overall_metrics = _eval_metrics(y_test_views, pred_p10, pred_p50, pred_p90)
    recent_avg = test_df["mean_past_views"].to_numpy(dtype=float)
    baseline_recent = _eval_metrics(y_test_views, recent_avg, recent_avg, recent_avg)

    # Breakdown by creator size
    subs_arr = test_df["past_subs"].to_numpy(dtype=float)
    by_size = {}
    for label, mask in [
        ("small_under_50k", subs_arr < 50_000),
        ("mid_50k_to_500k", (subs_arr >= 50_000) & (subs_arr < 500_000)),
        ("large_500k_plus", subs_arr >= 500_000),
    ]:
        if np.any(mask):
            by_size[label] = _eval_metrics(y_test_views[mask], pred_p10[mask], pred_p50[mask], pred_p90[mask])

    metrics_payload = {
        "model_version": "v0.1.0",
        "sim_date": str(SIM_DATE.date()),
        "lightgbm_test": overall_metrics,
        "baseline_recent_average": baseline_recent,
        "baseline_gemini_200": {"status": "not yet run (requires GEMINI_API_KEY)"},
        "by_creator_size": by_size,
        "q_offset": round(Q_offset, 5),
    }
    (MODEL_DIR / "metrics.json").write_text(json.dumps(metrics_payload, indent=2), encoding="utf-8")

    # Save preprocessing & manifest
    feature_names = BASE_NUM_COLS + [f"pca_{i}" for i in range(PCA_DIMS)]
    with (MODEL_DIR / "preprocessing.pkl").open("wb") as f:
        pickle.dump({"pca": pca, "cat_map": cat_map, "feature_names": feature_names}, f)

    split_cfg = json.loads((MODEL_DIR / "split_config.json").read_text(encoding="utf-8"))
    manifest = {
        "version": "v0.1.0",
        "data_hash": _file_sha256(PROCESSED_DIR / "features.parquet"),
        "split_dates": split_cfg["boundaries"],
        "features": feature_names,
        "q_offset": Q_offset,
    }
    (MODEL_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    # Build serving creator artifacts as of SIM_DATE
    videos = pd.read_parquet(PROCESSED_DIR / "videos.parquet")
    channels = pd.read_parquet(PROCESSED_DIR / "channels.parquet")
    ts = pd.read_parquet(PROCESSED_DIR / "timeseries.parquet")
    emb_df = pd.read_parquet(PROCESSED_DIR / "video_embeddings.parquet")
    emb_map = {
        did: np.asarray(vec, dtype=np.float32)
        for did, vec in zip(emb_df["display_id"].astype(str), emb_df["embedding"])
    }

    videos_before = videos[videos["upload_date"] < SIM_DATE].copy()
    ts_before = ts[ts["datetime"] < SIM_DATE].sort_values(["code", "datetime"])
    latest_subs = ts_before.groupby("code")["subs"].last().to_dict()

    rising_topics, creator_trends = _compute_rising_topics_and_creator_trends(videos_before)
    (MODEL_DIR / "rising_topics.json").write_text(json.dumps(rising_topics, indent=2), encoding="utf-8")

    creator_rows: list[dict] = []
    for ch in channels.to_dict("records"):
        code = str(ch["code"])
        grp = videos_before[videos_before["code"] == code].sort_values("upload_date")
        subs = int(latest_subs.get(code, 10_000))
        feats = compute_creator_history_features(grp, subs, video_embeddings=emb_map)
        if feats is None:
            continue

        emb_vec = feats["mean_embedding"]
        cat_code = cat_map.get(feats["top_past_category"], -1)
        x_row = np.hstack([
            np.array([[
                feats["past_subs"],
                feats["median_past_views"],
                feats["mean_past_views"],
                feats["past_like_ratio"],
                feats["spread_log_views"],
                feats["history_count"],
                cat_code,
            ]], dtype=float),
            pca.transform(emb_vec.reshape(1, -1)),
        ])

        q10 = float(models[0.1].predict(x_row)[0]) - Q_offset
        q50 = float(models[0.5].predict(x_row)[0])
        q90 = float(models[0.9].predict(x_row)[0]) + Q_offset
        qs = np.sort([q10, q50, q90])
        b_log = math.log1p(feats["median_past_views"])
        p10_v = int(max(0, round(math.expm1(qs[0] + b_log))))
        p50_v = int(max(p10_v, round(math.expm1(qs[1] + b_log))))
        p90_v = int(max(p50_v, round(math.expm1(qs[2] + b_log))))

        lk_delta = float(likes_model.predict(x_row)[0])
        pred_likes = int(max(0, round(math.expm1(lk_delta + math.log1p(feats["median_past_likes"])))))

        # Robust view spike z-score on creator's recent videos
        v_arr = grp["view_count"].tail(10).to_numpy(dtype=float)
        spike_z = float(abs(robust_z_score(v_arr[-1], v_arr[:-1]))) if len(v_arr) >= 4 else 0.0
        rel_score = float(max(0.0, min(1.0, 1.0 / (1.0 + feats["spread_log_views"]))))
        prices = compute_simulated_prices(code, subs, seed=SEED)
        tr_score, tr_topics = creator_trends.get(code, (0.0, []))

        creator_rows.append(
            {
                "code": code,
                "category": str(ch["category_cc"]),
                "subs_as_of": subs,
                "reliability": round(rel_score, 4),
                "sim_price": prices["middle"],
                "sim_price_low": prices["low"],
                "sim_price_high": prices["high"],
                "p10": p10_v,
                "p50": p50_v,
                "p90": p90_v,
                "likes": pred_likes,
                "history_count": feats["history_count"],
                "like_ratio": round(feats["past_like_ratio"], 5),
                "view_spike_z": round(spike_z, 3),
                "trend": round(tr_score, 4),
                "rising_topics": tr_topics,
                "embedding": emb_vec.astype(np.float32).tolist(),
            }
        )

    pd.DataFrame(creator_rows).to_parquet(MODEL_DIR / "creator_artifacts.parquet", index=False)
    _export_minilm_onnx(MODEL_DIR)
    print("Training, calibration, evaluation, and artifact export complete!")
    print("Test metrics:", json.dumps(metrics_payload, indent=2))


if __name__ == "__main__":
    train_and_evaluate()
