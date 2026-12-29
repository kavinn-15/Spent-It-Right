"""Idempotent database seeder for creators, model_runs, and predictions."""

from __future__ import annotations

import json
import uuid
from pathlib import Path

import pandas as pd
from sqlalchemy.dialects.postgresql import insert as pg_insert

from backend.config import settings
from backend.database.models import Creator, ModelRun, Prediction
from backend.database.session import SessionLocal


def seed_database() -> None:
    model_dir = settings.saved_models_dir / settings.model_version
    manifest = json.loads((model_dir / "manifest.json").read_text(encoding="utf-8"))
    metrics = json.loads((model_dir / "metrics.json").read_text(encoding="utf-8"))
    creators_df = pd.read_parquet(model_dir / "creator_artifacts.parquet")

    with SessionLocal() as db:
        mr_stmt = (
            pg_insert(ModelRun)
            .values(
                version=settings.model_version,
                data_hash=manifest["data_hash"],
                metrics_json=metrics,
            )
            .on_conflict_do_update(
                index_elements=["version"],
                set_={"data_hash": manifest["data_hash"], "metrics_json": metrics},
            )
        )
        db.execute(mr_stmt)

        for rec in creators_df.to_dict("records"):
            cr_stmt = (
                pg_insert(Creator)
                .values(
                    code=rec["code"],
                    category=rec["category"],
                    subs_as_of=int(rec["subs_as_of"]),
                    reliability=float(rec["reliability"]),
                    sim_price=int(rec["sim_price"]),
                )
                .on_conflict_do_update(
                    index_elements=["code"],
                    set_={
                        "category": rec["category"],
                        "subs_as_of": int(rec["subs_as_of"]),
                        "reliability": float(rec["reliability"]),
                        "sim_price": int(rec["sim_price"]),
                    },
                )
            )
            db.execute(cr_stmt)

            pred_id = uuid.uuid5(uuid.NAMESPACE_DNS, f"{settings.model_version}:{rec['code']}")
            pr_stmt = (
                pg_insert(Prediction)
                .values(
                    id=pred_id,
                    creator_code=rec["code"],
                    model_version=settings.model_version,
                    as_of_date=settings.sim_date,
                    p10=int(rec["p10"]),
                    p50=int(rec["p50"]),
                    p90=int(rec["p90"]),
                    likes=int(rec["likes"]),
                )
                .on_conflict_do_update(
                    index_elements=["id"],
                    set_={
                        "p10": int(rec["p10"]),
                        "p50": int(rec["p50"]),
                        "p90": int(rec["p90"]),
                        "likes": int(rec["likes"]),
                    },
                )
            )
            db.execute(pr_stmt)

        db.commit()
    print(f"Seeded {len(creators_df)} creators and predictions for {settings.model_version}.")


if __name__ == "__main__":
    seed_database()
