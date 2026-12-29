# Spend It Right — Submission Report Draft (EnCode 2027)

## 1. Problem & Solution
Brands routinely allocate creator marketing budgets using follower counts, which correlate poorly with expected post views and expose campaigns to high variance and unverified spikes. **Spend It Right** is an AI-native creator campaign planning copilot that converts a plain-language request (e.g., *"I have ₹10 lakh to promote a skincare brand targeting young adults..."*) into a risk-aware, explainable budget plan across three buckets: **Spend Now**, **Check First**, and **Hold Back**.

## 2. Architecture & Multi-Agent Design
- **Frontend:** React, Vite, Tailwind CSS, Recharts (5 pages: Campaign Workspace, Creator Explorer, Campaign Plan, Agent Intelligence, Evaluation Dashboard).
- **Backend:** FastAPI, SQLAlchemy, Alembic, Supabase PostgreSQL (RLS enabled, approved-plan immutability triggers), Google OR-Tools CP-SAT, ONNX Runtime (`all-MiniLM-L6-v2` query encoder).
- **Three Agents + Central Planner:**
  1. **Trend Scout:** Identifies rising topics from 8-week upload windows before `SIM_DATE = 2019-08-01` (>= 1.25x prior 8 weeks, >= 30 recent videos) and scores `trend[i]`.
  2. **Influencer Intel:** Scores brief-to-creator cosine similarity (`tau = 0.081`) and predicts views/likes with 80% conformal intervals.
  3. **Campaign Auditor:** Runs concentration caps (30%), wide-interval/history rules, and robust z-score trust checks (flags mean "check", never accusations).
  4. **Conflict Resolution:** Deterministic rules resolve agent disagreements in strict authority order (hard constraints -> user instructions -> risk rules -> predicted performance -> trend signals).
  5. **Gemini Guardrails:** Gemini is restricted to brief extraction, revision action mapping, and wording explanations; every number in LLM output is validated against factual outputs with deterministic template fallback.

## 3. Data & ML Methodology
- **Dataset:** YouNiverse (`df_channels_en.tsv.gz`, `df_timeseries_en.tsv.gz`, `yt_metadata_en.jsonl.gz`; MD5s verified against Zenodo 4650046).
- **Cleaning & Anonymisation:** Stratified sample of **800 channels** (`seed=42`), **112,805** timeseries rows, **72,924,794** raw video lines streamed -> **314,745** cleaned videos (`upload_date >= 2015-01-05`, >= 90 days old at crawl; **310,786** before `SIM_DATE = 2019-08-01`). Channel IDs replaced with codes (`C0001`–`C0800`).
- **Leakage-Free Features:** Planning-time inputs only (past subscribers strictly before upload, median/mean/spread of up to 10 prior videos >= 30 days earlier, past like ratio, past category, and 16-dim PCA of `all-MiniLM-L6-v2` history embeddings fitted on train only).
- **Chronological Splits:** `15,000` train / `3,720` val / `2,505` calibration / `3,775` test (25,000 sampled target videos).
- **Models & Calibration:** LightGBM quantile regression (`0.1`, `0.5`, `0.9`) tuned via 35 random-search trials on validation, plus split conformal calibration (`q_offset = 0.11489`).

## 4. Measured Results & Baselines (Untouched Test Set, n = 3,775)
| Method | MAE (views) | RMSE | Log MAE | 80% Coverage | Mean Width |
| --- | ---: | ---: | ---: | ---: | ---: |
| **Our LightGBM (Conformal)** | **50,522.7** | **401,132.1** | **1.1134** | **80.13%** | 173,224.3 |
| Creator Recent Average | 81,316.2 | 417,160.0 | 1.4797 | n/a | n/a |
| Gemini Guess (200 sample) | not yet run | — | — | — | — |

- **Coverage by Creator Size:** Small (<50k subs): `82.99%` (`n=1,323`); Mid (50k–500k): `79.49%` (`n=1,965`); Large (500k+): `74.95%` (`n=487`).
- **Optimization vs Most-Followed (₹10,00,000 budget):** Optimized plan achieved `1,027,893` expected views across `11` creators (`₹8,30,028` spend) vs `101,439` expected views across `4` creators (`₹8,49,577` spend) for the most-followed baseline. Removing Trend Scout changed `12` creator picks.

## 5. Limitations & Deployment
- Historical 2019 data (`SIM_DATE = 2019-08-01`); mostly English channels >10k subs; no verified audience age/location; all sponsorship prices are **SIMULATED**; views/likes are crawl-time snapshots; predictions reflect typical organic videos rather than sponsored posts.
- **Deployment Targets:** Vercel (frontend), Render Free (FastAPI + ONNX + OR-Tools), Supabase PostgreSQL (session pooler, port 5432, RLS enabled).
