# Design & Architecture Change Record

## v1.2 Proposed Changes (Pending Team Approval)

1. **Planning-time model inputs only** (`proposed, team approval pending`)
   - **Reason:** At campaign planning time, the sponsored video does not exist yet, so its title, tags, description, category, duration, and upload timing cannot be model inputs.
   - **Effect:** Model features use only past creator history (past subscribers, past views, like-to-view ratios, consistency, most common past category, and mean MiniLM embedding of up to 10 earlier eligible videos). Campaign brief is used for relevance filtering only.
   - **Verification:** Automated test ensures changing the target video's text, category, or duration leaves its features unchanged.

2. **Relevance filter (`tau`)** (`proposed, team approval pending`)
   - **Reason:** Maximizing predicted views alone could select a large creator unrelated to the brand's campaign.
   - **Effect:** `relevance[i] = cosine(brief_embedding, creator_embedding)`; creators below threshold `tau` (calibrated via 5 hand-labelled sample briefs, no test data) are excluded before optimization unless overridden by the user with a warning.
   - **Verification:** Automated test ensures an unrelated creator with high predicted views is not selected.

3. **Trend Scout's effect on selection** (`proposed, team approval pending`)
   - **Reason:** In v1.1, nothing in the optimizer used Trend Scout's output.
   - **Effect:** Rising topics (8-week window before `SIM_DATE` >= 1.25x previous 8 weeks, >= 30 recent videos) define `trend[i]` (share of creator's last 10 eligible videos on rising topics). Selection value is `(views - lambda * downside) * (1 + beta * trend[i])` with `beta = 0.10`. Displayed views remain unchanged.
   - **Verification:** Automated test ensures the trend bonus can flip a near tie between two otherwise similar creators.

---

## Departures & Clarifications from Blueprint v1.2

1. **`SIM_DATE = 2019-08-01`** (`Master Prompt §4`)
   - **Reason:** With the 90-day video age filter and late-October 2019 crawl dates, weeks after `2019-08-01` are incomplete and would distort trends.
   - **Effect:** All app views, trend windows, and creator embeddings use only records dated before `2019-08-01`, and every page displays this simulated "today" date.

2. **Split `requirements.txt` and `requirements-ml.txt`** (`Master Prompt §12 Phase 0`)
   - **Reason:** Render Free has 512 MB RAM; keeping `sentence-transformers` / `torch` out of runtime `requirements.txt` keeps the production service lightweight (query encoding uses `onnxruntime` + `tokenizers`).
   - **Effect:** Runtime uses `requirements.txt`; offline training and testing use `requirements-ml.txt`.

3. **Python 3.14.7 in local `.venv`**
   - **Reason:** Local environment has Python 3.14.7, and all locked packages in `requirements.txt` and `requirements-ml.txt` resolved with prebuilt Windows wheels.
   - **Effect:** Kept existing `.venv` on Python 3.14.7; Render runtime can pin `PYTHON_VERSION` (e.g., 3.12 or 3.14) when deploying.
