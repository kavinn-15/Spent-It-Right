# Spend It Right — Progress Log

## Completed Phases
- **Pre-Phase 0:** Verified raw YouNiverse `.gz` files in `data/raw/` via streaming (`ml/preprocessing/check_data.py`, `docs/data_inspection.md`).
- **Phase 0:** Created folder structure, `.gitignore`, `requirements.txt` / `requirements-ml.txt`, `.env.example`, `docs/changes.md`, and verified all package imports in `.venv`.
- **Phase 1:** Built and ran `ml/preprocessing/clean_data.py` (800 stratified channels, 314,745 cleaned videos, 310,786 before `SIM_DATE = 2019-08-01`), generated `docs/data_profile.md`, and passed `tests/test_phase1_data.py`.
- **Phase 2 & 7 (Database, API & Frontend):** Built SQLAlchemy models, Alembic migration `0001_initial_schema.py` (with RLS and approved-plan immutability triggers), idempotent `backend/database/seed.py`, all 15 FastAPI endpoints with CORS/rate/size limits, and the 5-page React + Vite + Tailwind + Recharts frontend (`npm.cmd run build` succeeded).
- **Phase 3:** Built shared planning-time feature module (`ml/feature_engineering/features.py`) and `build_dataset.py` (146,732 cached MiniLM embeddings; 15,000 train / 3,720 val / 2,505 cal / 3,775 test); passed `tests/test_phase3_leakage.py`.
- **Phase 4:** Trained LightGBM quantile models (`0.1`, `0.5`, `0.9`) + likes model (35 random-search trials), conformal calibration (`q_offset = 0.11489`, `80.13%` test coverage), exported `minilm.onnx`, and saved versioned artifacts in `ml/saved_models/v0.1.0/`.
- **Phase 5 & 6:** Implemented Trend Scout, Influencer Intel, Campaign Auditor, all 7 conflict rules, OR-Tools CP-SAT optimizer (`Safer`, `Balanced`, `Higher Upside`), simulated pricing, Gemini client with number validator & template fallback, and F17 flip-point; passed `tests/test_phase5_6_agents_optimizer.py`.
- **Phase 8 & 10:** Ran `calibrate_tau.py` (`tau = 0.081`), `optimize_eval.py`, `tests/test_phase8_api.py` (all 15 pytest tests passing), `README.md`, `render.yaml`, `vercel.json`, `docs/report_draft.md`, and `docs/demo_script.md`.
- **Stubs:** None (`stub_*` count = 0).

## Remaining Manual Steps (User Action Required)
- Fill `.env` with your `DATABASE_URL` (Supabase session pooler, port 5432) and `GEMINI_API_KEY`.
- Run `alembic upgrade head` and `python -m backend.database.seed` against Supabase (or local PostgreSQL for DB integration tests).
- Deploy backend to Render and frontend to Vercel using `render.yaml` and `vercel.json`, then run `pg_dump` before final submission.
- Commit your changes when ready (per user instruction: "Dont commit i will commit by myself").
