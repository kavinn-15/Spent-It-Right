# YouNiverse Dataset Inspection

**Inspection date:** 2026-12-29  
**Script:** `ml/preprocessing/check_data.py` (run from `data/raw/` using `.venv\Scripts\python.exe`)

> **Important Note:** All video metadata figures below (`yt_metadata_en.jsonl.gz`) are computed from a **sample of the first 200,000 rows**, not the full 13.6 GB dataset. The channel and timeseries files were streamed in full via chunked reads.

---

## 1. File Checksums (MD5)

Computed by streaming each `.gz` file in 8 MB binary chunks without decompressing to disk:

| File | Size (bytes) | MD5 Checksum |
| --- | ---: | --- |
| `df_channels_en.tsv.gz` | 5,960,728 | `aa4d90892aeaae40089b5825c87607c8` |
| `df_timeseries_en.tsv.gz` | 571,058,429 | `689cf552e2a2c906ab7e41c01b2a8627` |
| `yt_metadata_en.jsonl.gz` | 13,636,127,630 | `0514b2ee52ffaa2c9c27c539038feb60` |

---

## 2. Channel File (`df_channels_en.tsv.gz`)

- **Total rows:** 136,470
- **Unique channel IDs (`channel`):** 136,470
- **Column names (8):**
  `category_cc`, `join_date`, `channel`, `name_cc`, `subscribers_cc`, `videos_cc`, `subscriber_rank_sb`, `weights`
- **Date range (`join_date`):** `2004-09-16` to `2019-08-23`

---

## 3. Timeseries File (`df_timeseries_en.tsv.gz`)

- **Total rows:** 18,872,499
- **Column names (10):**
  `channel`, `category`, `datetime`, `views`, `delta_views`, `subs`, `delta_subs`, `videos`, `delta_videos`, `activity`
- **Date range (`datetime`):** `2015-01-05 00:00:00` to `2019-09-30 01:00:00`

---

## 4. Video Metadata File (`yt_metadata_en.jsonl.gz` — First 200,000 Rows Sample)

- **Sample size loaded:** 200,000 rows (out of the full 13.6 GB file)
- **Column names (12):**
  `categories`, `channel_id`, `crawl_date`, `description`, `dislike_count`, `display_id`, `duration`, `like_count`, `tags`, `title`, `upload_date`, `view_count`

### Null Percentages (Sampled Metadata)

| Field | Null % |
| --- | ---: |
| `channel_id` | 0.0000% |
| `view_count` | 0.0000% |
| `like_count` | 1.4130% |
| `upload_date` | 0.0000% |
| `crawl_date` | 0.0000% |
| `title` | 0.0000% |
| `duration` | 0.0000% |
| `categories` | 0.0000% |

### Date Ranges (Sampled Metadata)

- **`upload_date`:** `2006-01-15 00:00:00` to `2019-10-05 00:00:00`
- **`crawl_date`:** `2019-10-29 21:04:49.191395` to `2019-11-23 15:05:43.872762`

### Uniqueness & Referential Integrity (Sampled Metadata)

- **Duplicate `display_id` count (in sample):** `0`
- **Channel ID match against `df_channels_en.tsv.gz` (`channel` column):**
  - Sampled video rows matched: `200,000 / 200,000` (`100.0000%`)
  - Unique sampled `channel_id`s matched: `370 / 370` (`100.0000%`)

---

## 5. Observed Notes / Potential Caveats

1. **Channel ID column naming differs across files:** `df_channels_en.tsv.gz` and `df_timeseries_en.tsv.gz` use `channel`, whereas `yt_metadata_en.jsonl.gz` uses `channel_id`.
2. **Sample locality:** The first 200,000 videos in `yt_metadata_en.jsonl.gz` belong to only 370 unique channels (likely ordered by channel in the JSONL file), so null rates (e.g., `like_count` at 1.4130%), date ranges, and channel match rates may differ across the rest of the 13.6 GB file.
3. **`.gitignore`:** Created `.gitignore` with `data/` and `*.gz` so raw data files are not committed.
