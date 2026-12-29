"""Phase 1 tests: schema, anonymisation, deduplication, and date/age rules."""

from pathlib import Path
import pandas as pd


def test_processed_files_exist_and_anonymised():
    proc = Path("data/processed")
    channels = pd.read_parquet(proc / "channels.parquet")
    videos = pd.read_parquet(proc / "videos.parquet")
    ts = pd.read_parquet(proc / "timeseries.parquet")

    assert 500 <= len(channels) <= 1000
    assert "name_cc" not in channels.columns
    assert "channel" not in channels.columns
    assert "channel_id" not in videos.columns
    assert "channel" not in ts.columns
    assert channels["code"].str.match(r"^C\d{4}$").all()


def test_video_dedup_and_date_rules():
    videos = pd.read_parquet("data/processed/videos.parquet")
    assert videos["display_id"].is_unique
    assert (videos["upload_date"] >= pd.Timestamp("2015-01-05")).all()
    age_days = (videos["crawl_date"] - videos["upload_date"]).dt.total_seconds() / 86400.0
    assert (age_days >= 90.0).all()
    assert (videos["view_count"] >= 0).all()
