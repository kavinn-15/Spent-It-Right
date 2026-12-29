# Spend It Right — AI-Native Creator Campaign Planning Copilot

Built for **EnCode 2027 (E-Cell IIT Guwahati with Live2.ai)**.

## Architecture
- **Frontend:** React, Vite, Tailwind CSS, Recharts (`frontend/`)
- **Backend:** FastAPI, SQLAlchemy, Alembic, `psycopg`, Google OR-Tools CP-SAT, ONNX Runtime (`backend/`)
- **ML Pipeline:** LightGBM Quantile Regression + Conformal Calibration + `all-MiniLM-L6-v2` embeddings (`ml/`)
- **Database:** Supabase PostgreSQL (session pooler, port 5432, `sslmode=require`, RLS enabled)

## Reproducible Setup (Fresh Clone)

### 1. Python Environment
```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-ml.txt
```

### 2. Data Preparation & ML Pipeline
Place the YouNiverse raw files (`df_channels_en.tsv.gz`, `df_timeseries_en.tsv.gz`, `yt_metadata_en.jsonl.gz`) in `data/raw/`.
```powershell
.venv\Scripts\python.exe ml/preprocessing/check_data.py
.venv\Scripts\python.exe ml/preprocessing/clean_data.py
.venv\Scripts\python.exe -m ml.feature_engineering.build_dataset
.venv\Scripts\python.exe -m ml.training.train_models
.venv\Scripts\python.exe -m ml.evaluation.calibrate_tau
.venv\Scripts\python.exe -m ml.evaluation.optimize_eval
```

### 3. Database & Seeding
Copy `.env.example` to `.env` and set `DATABASE_URL` (and optionally `GEMINI_API_KEY`).
```powershell
.venv\Scripts\alembic.exe upgrade head
.venv\Scripts\python.exe -m backend.database.seed
```

### 4. Run Backend & Frontend
```powershell
# Backend
.venv\Scripts\uvicorn.exe backend.main:app --reload --port 8000

# Frontend (in frontend/)
npm.cmd install
npm.cmd run dev
```

### 5. Run Tests
```powershell
.venv\Scripts\python.exe -m pytest -v
```
