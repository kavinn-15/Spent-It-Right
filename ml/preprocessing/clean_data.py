"""Stream-based cleaning and anonymisation pipeline for the YouNiverse dataset."""

from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path

import numpy as np
import pandas as pd

SEED = 42
TARGET_CHANNELS = 800
MIN_UPLOAD_DATE = pd.Timestamp("2015-01-05")
SIM_DATE = pd.Timestamp("2019-08-01")
MIN_AGE_AT_CRAWL_DAYS = 90

RAW_DIR = Path("data/raw")
PROCESSED_DIR = Path("data/processed")


def select_stratified_channels(
    channels_path: Path,
    timeseries_path: Path,
    n_channels: int = TARGET_CHANNELS,
    seed: int = SEED,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Select ~n_channels that appear in timeseries, stratified by category_cc."""
    ts_channels: set[str] = set()
    for chunk in pd.read_csv(
        timeseries_path,
        sep="\t",
        compression="gzip",
        usecols=["channel"],
        chunksize=200_000,
    ):
        ts_channels.update(chunk["channel"].dropna().astype(str))

    ch_df = pd.read_csv(channels_path, sep="\t", compression="gzip", low_memory=False)
    ch_df["channel"] = ch_df["channel"].astype(str)
    ch_df = ch_df[ch_df["channel"].isin(ts_channels)].copy()
    ch_df["category_cc"] = ch_df["category_cc"].fillna("Unknown").astype(str)

    rng = np.random.default_rng(seed)
    total = len(ch_df)
    selected_parts: list[pd.DataFrame] = []

    for cat, group in ch_df.groupby("category_cc", sort=True):
        alloc = max(1, int(round(len(group) / total * n_channels)))
        alloc = min(alloc, len(group))
        idx = rng.choice(group.index.to_numpy(), size=alloc, replace=False)
        selected_parts.append(group.loc[idx])

    selected = pd.concat(selected_parts, ignore_index=True)
    if len(selected) > n_channels:
        keep_idx = rng.choice(selected.index.to_numpy(), size=n_channels, replace=False)
        selected = selected.loc[keep_idx].reset_index(drop=True)

    selected = selected.sort_values("channel").reset_index(drop=True)
    selected["code"] = [f"C{i + 1:04d}" for i in range(len(selected))]

    mapping = selected[["channel", "code"]].copy()
    anon_channels = selected[["code", "category_cc", "join_date"]].copy()
    return anon_channels, mapping


def clean_timeseries(
    timeseries_path: Path, mapping: pd.DataFrame
) -> pd.DataFrame:
    """Stream timeseries and keep only selected channels, anonymised to code."""
    code_map = dict(zip(mapping["channel"], mapping["code"]))
    selected_ids = set(code_map.keys())
    parts: list[pd.DataFrame] = []

    for chunk in pd.read_csv(
        timeseries_path, sep="\t", compression="gzip", chunksize=200_000, low_memory=False
    ):
        chunk["channel"] = chunk["channel"].astype(str)
        sub = chunk[chunk["channel"].isin(selected_ids)].copy()
        if sub.empty:
            continue
        sub["code"] = sub["channel"].map(code_map)
        sub["datetime"] = pd.to_datetime(sub["datetime"], errors="coerce")
        sub = sub.dropna(subset=["code", "datetime", "subs"])
        sub = sub[
            ["code", "category", "datetime", "views", "delta_views", "subs", "delta_subs", "videos", "delta_videos", "activity"]
        ]
        parts.append(sub)

    ts_df = pd.concat(parts, ignore_index=True)
    ts_df = ts_df.sort_values(["code", "datetime"]).reset_index(drop=True)
    return ts_df


def attach_past_subscribers(
    videos_df: pd.DataFrame, ts_df: pd.DataFrame
) -> pd.DataFrame:
    """Join the last timeseries subs record strictly before upload_date."""
    if videos_df.empty:
        videos_df["past_subs"] = np.nan
        return videos_df

    ts_clean = ts_df[["code", "datetime", "subs"]].dropna().sort_values("datetime")
    vid_sorted = videos_df.sort_values("upload_date").reset_index(drop=True)

    merged = pd.merge_asof(
        vid_sorted,
        ts_clean.rename(columns={"datetime": "ts_datetime", "subs": "past_subs"}),
        left_on="upload_date",
        right_on="ts_datetime",
        by="code",
        direction="backward",
        allow_exact_matches=False,
    )
    return merged.drop(columns=["ts_datetime"])


def stream_and_clean_videos(
    metadata_path: Path,
    mapping: pd.DataFrame,
    limit: int | None = None,
) -> tuple[pd.DataFrame, dict[str, int]]:
    """Stream yt_metadata_en.jsonl.gz, filter to selected channels, deduplicate, and validate."""
    code_map = dict(zip(mapping["channel"], mapping["code"]))
    selected_ids = set(code_map.keys())

    stats = {
        "total_scanned": 0,
        "matched_channel": 0,
        "after_dedup": 0,
        "after_valid_fields": 0,
        "after_date_and_age": 0,
        "before_sim_date": 0,
        "on_or_after_sim_date": 0,
    }

    records: list[dict] = []
    seen_display_ids: set[str] = set()

    with gzip.open(metadata_path, "rt", encoding="utf-8") as f:
        for idx, line in enumerate(f):
            if limit is not None and idx >= limit:
                break
            stats["total_scanned"] += 1
            obj = json.loads(line)
            ch_id = str(obj.get("channel_id", ""))
            if ch_id not in selected_ids:
                continue
            stats["matched_channel"] += 1

            disp_id = obj.get("display_id")
            if not disp_id or disp_id in seen_display_ids:
                continue
            seen_display_ids.add(disp_id)
            stats["after_dedup"] += 1

            views = obj.get("view_count")
            upload_raw = obj.get("upload_date")
            crawl_raw = obj.get("crawl_date")
            if views is None or upload_raw is None or crawl_raw is None:
                continue

            records.append(
                {
                    "display_id": str(disp_id),
                    "code": code_map[ch_id],
                    "upload_date": upload_raw,
                    "crawl_date": crawl_raw,
                    "view_count": views,
                    "like_count": obj.get("like_count"),
                    "dislike_count": obj.get("dislike_count"),
                    "duration": obj.get("duration"),
                    "categories": obj.get("categories"),
                    "title": str(obj.get("title") or ""),
                    "tags": str(obj.get("tags") or ""),
                    "description": str(obj.get("description") or "")[:500],
                }
            )

    df = pd.DataFrame.from_records(records)
    if df.empty:
        return df, stats

    df["upload_date"] = pd.to_datetime(df["upload_date"], errors="coerce")
    df["crawl_date"] = pd.to_datetime(df["crawl_date"], errors="coerce")
    df["view_count"] = pd.to_numeric(df["view_count"], errors="coerce")
    df["like_count"] = pd.to_numeric(df["like_count"], errors="coerce")
    df = df.dropna(subset=["upload_date", "crawl_date", "view_count"])
    df = df[df["view_count"] >= 0].copy()
    stats["after_valid_fields"] = len(df)

    age_days = (df["crawl_date"] - df["upload_date"]).dt.total_seconds() / 86400.0
    df = df[(df["upload_date"] >= MIN_UPLOAD_DATE) & (age_days >= MIN_AGE_AT_CRAWL_DAYS)].copy()
    stats["after_date_and_age"] = len(df)

    stats["before_sim_date"] = int((df["upload_date"] < SIM_DATE).sum())
    stats["on_or_after_sim_date"] = int((df["upload_date"] >= SIM_DATE).sum())

    df = df.sort_values(["code", "upload_date", "display_id"]).reset_index(drop=True)
    return df, stats


def write_profile_report(
    out_path: Path,
    channels_df: pd.DataFrame,
    ts_df: pd.DataFrame,
    videos_df: pd.DataFrame,
    stats: dict[str, int],
    limit: int | None,
) -> None:
    """Write docs/data_profile.md summarizing cleaned counts and SIM_DATE verification."""
    cat_counts = channels_df["category_cc"].value_counts().head(10)
    cat_lines = "\n".join(f"- {cat}: {cnt}" for cat, cnt in cat_counts.items())

    past_subs_cov = (
        float(videos_df["past_subs"].notna().mean() * 100.0) if not videos_df.empty else 0.0
    )
    like_cov = (
        float(videos_df["like_count"].notna().mean() * 100.0) if not videos_df.empty else 0.0
    )
    min_up = videos_df["upload_date"].min() if not videos_df.empty else "N/A"
    max_up = videos_df["upload_date"].max() if not videos_df.empty else "N/A"

    content = f"""# Cleaned Dataset Profile Report

- **Mode:** {"Trial (--limit=" + str(limit) + ")" if limit else "Full run"}
- **SIM_DATE:** `{SIM_DATE.date()}`
- **Stratified Seed:** `{SEED}`

## Counts
- **Selected channels:** {len(channels_df):,}
- **Timeseries rows (selected channels):** {len(ts_df):,}
- **Total raw video lines scanned:** {stats["total_scanned"]:,}
- **Matched selected channels:** {stats["matched_channel"]:,}
- **After deduplicating `display_id`:** {stats["after_dedup"]:,}
- **After valid views & dates:** {stats["after_valid_fields"]:,}
- **After `upload_date >= 2015-01-05` & `>= 90 days` old at crawl:** {stats["after_date_and_age"]:,}
- **Videos before `SIM_DATE` (`2019-08-01`):** {stats["before_sim_date"]:,}
- **Videos on/after `SIM_DATE` (`2019-08-01`):** {stats["on_or_after_sim_date"]:,}

## Coverage & Ranges
- **Upload date range:** `{min_up}` to `{max_up}`
- **`past_subs` coverage:** {past_subs_cov:.2f}%
- **`like_count` coverage:** {like_cov:.2f}%

## Top Channel Categories (Selected)
{cat_lines}
"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(content, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Clean and anonymise YouNiverse subset.")
    parser.add_argument("--limit", type=int, default=None, help="Scan only first N video lines (trial mode).")
    parser.add_argument("--n-channels", type=int, default=TARGET_CHANNELS, help="Number of stratified channels.")
    args = parser.parse_args()

    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    channels_path = RAW_DIR / "df_channels_en.tsv.gz"
    timeseries_path = RAW_DIR / "df_timeseries_en.tsv.gz"
    metadata_path = RAW_DIR / "yt_metadata_en.jsonl.gz"

    print(f"Selecting {args.n_channels} stratified channels (seed={SEED})...")
    anon_channels, mapping = select_stratified_channels(
        channels_path, timeseries_path, n_channels=args.n_channels, seed=SEED
    )
    print(f"Selected {len(anon_channels)} channels.")

    print("Cleaning timeseries for selected channels...")
    ts_df = clean_timeseries(timeseries_path, mapping)
    print(f"Timeseries rows: {len(ts_df):,}")

    print(f"Streaming videos (limit={args.limit})...")
    videos_df, stats = stream_and_clean_videos(metadata_path, mapping, limit=args.limit)
    videos_df = attach_past_subscribers(videos_df, ts_df)
    print(f"Cleaned videos: {len(videos_df):,}")

    if args.limit is None:
        anon_channels.to_parquet(PROCESSED_DIR / "channels.parquet", index=False)
        mapping.to_parquet(PROCESSED_DIR / "channel_mapping.parquet", index=False)
        ts_df.to_parquet(PROCESSED_DIR / "timeseries.parquet", index=False)
        videos_df.to_parquet(PROCESSED_DIR / "videos.parquet", index=False)
        write_profile_report(
            Path("docs/data_profile.md"), anon_channels, ts_df, videos_df, stats, args.limit
        )
        print("Saved full anonymised parquet files to data/processed/ and docs/data_profile.md")
    else:
        print("Trial run complete (no production parquet overwritten).")


if __name__ == "__main__":
    main()
