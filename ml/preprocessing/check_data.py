"""Stream-based verification script for the raw YouNiverse dataset files."""

from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path

import pandas as pd

CHANNELS_FILE = "df_channels_en.tsv.gz"
TIMESERIES_FILE = "df_timeseries_en.tsv.gz"
METADATA_FILE = "yt_metadata_en.jsonl.gz"

TARGET_METADATA_FIELDS = [
    "channel_id",
    "view_count",
    "like_count",
    "upload_date",
    "crawl_date",
    "title",
    "duration",
    "categories",
]


def resolve_data_dir() -> Path:
    """Use current directory when run from data/raw, otherwise data/raw."""
    cwd = Path.cwd()
    if (cwd / CHANNELS_FILE).exists():
        return cwd
    candidate = cwd / "data" / "raw"
    if (candidate / CHANNELS_FILE).exists():
        return candidate
    raise FileNotFoundError(
        f"Could not find {CHANNELS_FILE} in {cwd} or {candidate}"
    )


def compute_md5(path: Path, chunk_size: int = 8 * 1024 * 1024) -> str:
    """Compute MD5 checksum of a file by streaming binary chunks."""
    digest = hashlib.md5()
    with path.open("rb") as f:
        while chunk := f.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def inspect_channels(path: Path) -> tuple[list[str], int, set[str], str | None, str | None]:
    """Stream df_channels_en.tsv.gz in chunks and return schema, count, IDs, and join_date range."""
    columns: list[str] = []
    total_rows = 0
    channel_ids: set[str] = set()
    min_join: str | None = None
    max_join: str | None = None

    for chunk in pd.read_csv(
        path, sep="\t", compression="gzip", chunksize=50_000, low_memory=False
    ):
        if not columns:
            columns = list(chunk.columns)
        total_rows += len(chunk)
        if "channel" in chunk.columns:
            channel_ids.update(chunk["channel"].dropna().astype(str))
        if "join_date" in chunk.columns:
            dates = chunk["join_date"].dropna().astype(str)
            if not dates.empty:
                cmin, cmax = dates.min(), dates.max()
                min_join = cmin if min_join is None or cmin < min_join else min_join
                max_join = cmax if max_join is None or cmax > max_join else max_join

    return columns, total_rows, channel_ids, min_join, max_join


def inspect_timeseries(path: Path) -> tuple[list[str], int, str | None, str | None]:
    """Stream df_timeseries_en.tsv.gz in chunks and return schema, row count, and datetime range."""
    columns: list[str] = []
    total_rows = 0
    min_dt: str | None = None
    max_dt: str | None = None

    for chunk in pd.read_csv(
        path, sep="\t", compression="gzip", chunksize=100_000, low_memory=False
    ):
        if not columns:
            columns = list(chunk.columns)
        total_rows += len(chunk)
        if "datetime" in chunk.columns:
            dts = chunk["datetime"].dropna().astype(str)
            if not dts.empty:
                cmin, cmax = dts.min(), dts.max()
                min_dt = cmin if min_dt is None or cmin < min_dt else min_dt
                max_dt = cmax if max_dt is None or cmax > max_dt else max_dt

    return columns, total_rows, min_dt, max_dt


def load_metadata_sample(path: Path, sample_limit: int) -> tuple[pd.DataFrame, list[str]]:
    """Stream the first `sample_limit` JSONL records from yt_metadata_en.jsonl.gz."""
    records: list[dict] = []
    seen_keys: dict[str, None] = {}

    with gzip.open(path, "rt", encoding="utf-8") as f:
        for idx, line in enumerate(f):
            if idx >= sample_limit:
                break
            obj = json.loads(line)
            for k in obj.keys():
                seen_keys.setdefault(k, None)
            records.append(obj)

    df = pd.DataFrame.from_records(records)
    return df, list(seen_keys.keys())


def inspect_metadata_with_fallback(path: Path) -> tuple[pd.DataFrame, list[str], int]:
    """Sample 200,000 videos, falling back to 50,000 on MemoryError."""
    for limit in (200_000, 50_000):
        try:
            df, keys = load_metadata_sample(path, limit)
            return df, keys, limit
        except MemoryError:
            print(f"MemoryError at {limit} rows; falling back...")
    raise MemoryError("Unable to load even 50,000 metadata rows.")


def main() -> None:
    data_dir = resolve_data_dir()
    channels_path = data_dir / CHANNELS_FILE
    timeseries_path = data_dir / TIMESERIES_FILE
    metadata_path = data_dir / METADATA_FILE

    print("=== 1. Channel File ===")
    ch_cols, ch_rows, channel_ids, min_join, max_join = inspect_channels(channels_path)
    print(f"Columns ({len(ch_cols)}): {ch_cols}")
    print(f"Total rows: {ch_rows:,}")
    print(f"Unique channel IDs ('channel'): {len(channel_ids):,}")
    print(f"join_date range: {min_join} to {max_join}")

    print("\n=== 2. Timeseries File ===")
    ts_cols, ts_rows, min_dt, max_dt = inspect_timeseries(timeseries_path)
    print(f"Columns ({len(ts_cols)}): {ts_cols}")
    print(f"Total rows: {ts_rows:,}")
    print(f"datetime range: {min_dt} to {max_dt}")

    print("\n=== 3. Video Metadata File (Sample) ===")
    meta_df, meta_cols, sample_size = inspect_metadata_with_fallback(metadata_path)
    print(f"Sample size requested/loaded: {sample_size:,} / {len(meta_df):,}")
    print(f"Columns ({len(meta_cols)}): {meta_cols}")

    print("\nNull percentages (sampled metadata):")
    for field in TARGET_METADATA_FIELDS:
        if field in meta_df.columns:
            null_pct = meta_df[field].isna().mean() * 100.0
            print(f"  {field}: {null_pct:.4f}%")
        else:
            print(f"  {field}: MISSING COLUMN")

    print("\nDate ranges (sampled metadata):")
    for date_col in ("upload_date", "crawl_date"):
        if date_col in meta_df.columns:
            vals = meta_df[date_col].dropna().astype(str)
            if not vals.empty:
                print(f"  {date_col}: {vals.min()} to {vals.max()}")
            else:
                print(f"  {date_col}: all null")
        else:
            print(f"  {date_col}: MISSING COLUMN")

    if "display_id" in meta_df.columns:
        dup_count = int(meta_df["display_id"].duplicated().sum())
        print(f"\nDuplicate display_id count (in sample): {dup_count:,}")
    else:
        print("\ndisplay_id: MISSING COLUMN")

    if "channel_id" in meta_df.columns:
        sampled_ch = meta_df["channel_id"].dropna().astype(str)
        row_matches = sampled_ch.isin(channel_ids)
        unique_sampled_ch = set(sampled_ch)
        unique_matches = unique_sampled_ch & channel_ids
        row_share = (row_matches.mean() * 100.0) if len(sampled_ch) else 0.0
        uniq_share = (
            (len(unique_matches) / len(unique_sampled_ch) * 100.0)
            if unique_sampled_ch
            else 0.0
        )
        print(
            f"\nChannel ID match against {CHANNELS_FILE} ('channel' column):"
        )
        print(
            f"  Sampled video rows matched: {int(row_matches.sum()):,} / {len(sampled_ch):,} ({row_share:.4f}%)"
        )
        print(
            f"  Unique sampled channel_ids matched: {len(unique_matches):,} / {len(unique_sampled_ch):,} ({uniq_share:.4f}%)"
        )
    else:
        print("\nchannel_id: MISSING COLUMN")


if __name__ == "__main__":
    main()
