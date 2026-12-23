import contextlib
import logging
import sqlite3
from pathlib import Path
import polars as pl

log = logging.getLogger("weather.load")

SCHEMA = """
CREATE TABLE IF NOT EXISTS daily_weather (
    city TEXT NOT NULL,
    day TEXT NOT NULL,
    temp_min REAL,
    temp_max REAL,
    temp_mean REAL,
    rain_mm REAL,
    PRIMARY KEY (city, day)
)
"""

UPSERT_SQL = """
INSERT INTO daily_weather (city, day, temp_min, temp_max, temp_mean, rain_mm)
VALUES (?, ?, ?, ?, ?, ?)
ON CONFLICT(city, day) DO UPDATE SET
    temp_min = excluded.temp_min,
    temp_max = excluded.temp_max,
    temp_mean = excluded.temp_mean,
    rain_mm = excluded.rain_mm
"""


def write_parquet(daily, parquet_dir):
    out = Path(parquet_dir)
    out.mkdir(parents=True, exist_ok=True)

    partitioned = daily.with_columns(
        pl.col("day").dt.to_string("%Y-%m").alias("month")
    )
    for (city, month), group in partitioned.group_by(["city", "month"]):
        part_dir = out / f"city={city}" / f"month={month}"
        part_dir.mkdir(parents=True, exist_ok=True)
        group.drop("month").write_parquet(part_dir / "data.parquet")

    log.info("wrote partitioned parquet to %s", out)


def write_sqlite(daily, db_path):
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    rows = (
        daily.with_columns(pl.col("day").dt.to_string("%Y-%m-%d"))
        .select(["city", "day", "temp_min", "temp_max", "temp_mean", "rain_mm"])
        .iter_rows()
    )

    with contextlib.closing(sqlite3.connect(path)) as conn:
        with conn:
            conn.execute(SCHEMA)
            conn.executemany(UPSERT_SQL, rows)
            total = conn.execute("SELECT COUNT(*) FROM daily_weather").fetchone()[0]

    log.info("upserted %d rows into %s (table total: %d)", daily.height, path, total)


def load(daily, cfg):
    write_parquet(daily, cfg["paths"]["parquet_dir"])
    write_sqlite(daily, cfg["paths"]["db_path"])