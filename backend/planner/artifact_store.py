"""Startup artifact loader: manifest, metrics, calibration, creator table, and ONNX query encoder."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from backend.config import settings


class ArtifactStore:
    def __init__(self) -> None:
        self.loaded: bool = False
        self.version: str = settings.model_version
        self.manifest: dict[str, Any] = {}
        self.metrics: dict[str, Any] = {}
        self.calibration_residuals: list[float] = []
        self.rising_topics: list[dict[str, Any]] = []
        self.creators: list[dict[str, Any]] = []
        self.creator_embeddings: np.ndarray | None = None
        self.tau: float = 0.15
        self._onnx_session = None
        self._tokenizer = None

    def load(self, model_dir: Path | None = None) -> None:
        base = model_dir or (settings.saved_models_dir / settings.model_version)
        manifest_path = base / "manifest.json"
        if not manifest_path.exists():
            self.loaded = False
            return

        self.manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if self.manifest.get("version") != settings.model_version:
            raise RuntimeError(
                f"Model version mismatch: expected {settings.model_version}, got {self.manifest.get('version')}"
            )

        metrics_path = base / "metrics.json"
        if metrics_path.exists():
            self.metrics = json.loads(metrics_path.read_text(encoding="utf-8"))

        cal_path = base / "calibration.json"
        if cal_path.exists():
            self.calibration_residuals = json.loads(cal_path.read_text(encoding="utf-8")).get("residuals_sample", [])

        rt_path = base / "rising_topics.json"
        if rt_path.exists():
            self.rising_topics = json.loads(rt_path.read_text(encoding="utf-8"))

        tau_path = base / "tau_config.json"
        if tau_path.exists():
            self.tau = float(json.loads(tau_path.read_text(encoding="utf-8")).get("tau", 0.15))

        creators_path = base / "creator_artifacts.parquet"
        if creators_path.exists():
            df = pd.read_parquet(creators_path)
            self.creators = df.to_dict("records")
            if "embedding" in df.columns and len(df) > 0:
                self.creator_embeddings = np.vstack(
                    [np.asarray(e, dtype=np.float32) for e in df["embedding"]]
                )

        onnx_path = base / "minilm.onnx"
        tok_path = base / "tokenizer" / "tokenizer.json"
        if onnx_path.exists() and tok_path.exists():
            import onnxruntime as ort
            from tokenizers import Tokenizer

            self._onnx_session = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
            self._tokenizer = Tokenizer.from_file(str(tok_path))
            self._tokenizer.enable_truncation(max_length=128)
            self._tokenizer.enable_padding(length=128)

        self.loaded = True

    def encode_query(self, text: str) -> np.ndarray | None:
        """Encode campaign brief text with ONNX Runtime + tokenizers."""
        if self._onnx_session is None or self._tokenizer is None:
            return None
        enc = self._tokenizer.encode(text)
        input_ids = np.array([enc.ids], dtype=np.int64)
        attention_mask = np.array([enc.attention_mask], dtype=np.int64)
        outputs = self._onnx_session.run(
            None, {"input_ids": input_ids, "attention_mask": attention_mask}
        )[0]
        mask = attention_mask[:, :, None].astype(np.float32)
        pooled = np.sum(outputs * mask, axis=1) / np.maximum(1e-9, np.sum(mask, axis=1))
        norm = np.linalg.norm(pooled, axis=1, keepdims=True)
        return (pooled / np.maximum(1e-9, norm))[0]

    def score_creators_for_brief(self, brief_text: str) -> list[dict[str, Any]]:
        """Attach cosine relevance to each creator record."""
        q_vec = self.encode_query(brief_text)
        if q_vec is not None and self.creator_embeddings is not None:
            sims = self.creator_embeddings @ q_vec
        else:
            sims = np.full(len(self.creators), 0.25, dtype=float)

        out: list[dict[str, Any]] = []
        for rec, rel in zip(self.creators, sims):
            item = {k: v for k, v in rec.items() if k != "embedding"}
            item["relevance"] = round(float(rel), 4)
            out.append(item)
        return out


artifact_store = ArtifactStore()
