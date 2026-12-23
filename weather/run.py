import argparse
import contextlib
import logging
import sqlite3
import time
import tomllib
from datetime import date, datetime, timezone
from pathlib import Path

from weather.extract import extract
from weather.load import load
from weather.report import report
from weather.transform import transform

RUNS_SCHEMA = """
CREATE TABLE IF NOT EXISTS pipeline_runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    finished_at TEXT NOT NULL,
    duration_sec REAL,
    start_date TEXT,
    end_date TEXT,
    status TEXT NOT NULL,
    rows_loaded INTEGER NOT NULL DEFAULT 0,
    error_message TEXT
)
"""

INSERT_RUN_SQL = """
INSERT INTO pipeline_runs (
    started_at, finished_at, duration_sec,
    start_date, end_date, status, rows_loaded, error_message
)
VALUES (?, ?, ?, ?, ?, ?, ?, ?)
"""


def load_config(path):
    with Path(path).open("rb") as f:
        return tomllib.load(f)


def parse_args():
    parser = argparse.ArgumentParser(description="Run the daily weather ETL pipeline.")
    parser.add_argument(
        "--config",
        default="weather/config.toml",
        help="Path to TOML config file (default: weather/config.toml)",
    )
    parser.add_argument("--start", help="Override start_date (YYYY-MM-DD)")
    parser.add_argument("--end", help="Override end_date (YYYY-MM-DD)")
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Ignore local raw JSON cache and re-fetch from API",
    )
    return parser.parse_args()


def validate_dates(start, end):
    try:
        start_d = date.fromisoformat(start)
        end_d = date.fromisoformat(end)
    except ValueError as e:
        raise ValueError(f"Invalid date format (expected YYYY-MM-DD): {e}") from e

    if start_d > end_d:
        raise ValueError(f"start_date ({start}) must be <= end_date ({end})")


def record_run(db_path, started_at, finished_at, duration_sec, start_date, end_date, status, rows_loaded=0, error_message=None):
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.closing(sqlite3.connect(path)) as conn:
        with conn:
            conn.execute(RUNS_SCHEMA)
            conn.execute(
                INSERT_RUN_SQL,
                (started_at, finished_at, round(duration_sec, 2), start_date, end_date, status, rows_loaded, error_message),
            )


def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    args = parse_args()
    cfg = load_config(args.config)
    db_path = cfg["paths"]["db_path"]

    start = args.start or cfg["pipeline"]["start_date"]
    end = args.end or cfg["pipeline"]["end_date"]

    started_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    t0 = time.perf_counter()
    rows_loaded = 0

    try:
        validate_dates(start, end)
        raw_files = extract(cfg, start=start, end=end, refresh=args.refresh)
        daily = transform(raw_files)
        load(daily, cfg)
        rows_loaded = daily.height
        report(db_path, start=start, end=end)
    except Exception as e:
        finished_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        record_run(
            db_path, started_at, finished_at, time.perf_counter() - t0,
            start, end, status="FAILED", rows_loaded=rows_loaded, error_message=str(e),
        )
        raise

    finished_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    record_run(
        db_path, started_at, finished_at, time.perf_counter() - t0,
        start, end, status="SUCCESS", rows_loaded=rows_loaded,
    )


if __name__ == "__main__":
    main()