import json
import logging
from pathlib import Path
import polars as pl

log = logging.getLogger("weather.transform")


def load_hourly(raw_files):
    frames = []
    for city, path in raw_files:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        hourly = payload["hourly"]
        df = pl.DataFrame(
            {
                "city": city,
                "time": hourly["time"],
                "temperature_2m": hourly["temperature_2m"],
                "precipitation": hourly["precipitation"],
            }
        ).with_columns(
            pl.col("time").str.strptime(pl.Datetime, "%Y-%m-%dT%H:%M")
        )
        frames.append(df)
    return pl.concat(frames)


def validate(hourly):
    problems = []

    dupes = hourly.select(pl.len() - pl.struct(["city", "time"]).n_unique()).item()
    if dupes > 0:
        problems.append(f"{dupes} duplicate (city, time) rows")

    null_temps = hourly["temperature_2m"].null_count()
    if null_temps > 0:
        problems.append(f"{null_temps} null temperature_2m values")

    out_of_range = hourly.filter(
        (pl.col("temperature_2m") < -60) | (pl.col("temperature_2m") > 60)
    ).height
    if out_of_range > 0:
        problems.append(f"{out_of_range} temperature_2m values outside [-60, 60] C")

    null_rain = hourly["precipitation"].null_count()
    if null_rain > 0:
        problems.append(f"{null_rain} null precipitation values")

    neg_rain = hourly.filter(pl.col("precipitation") < 0).height
    if neg_rain > 0:
        problems.append(f"{neg_rain} negative precipitation values")

    if problems:
        raise ValueError("Validation failed: " + "; ".join(problems))


def aggregate_daily(hourly):
    return (
        hourly.with_columns(pl.col("time").dt.date().alias("day"))
        .group_by(["city", "day"])
        .agg(
            pl.col("temperature_2m").min().alias("temp_min"),
            pl.col("temperature_2m").max().alias("temp_max"),
            pl.col("temperature_2m").mean().round(2).alias("temp_mean"),
            pl.col("precipitation").sum().round(2).alias("rain_mm"),
        )
        .sort(["city", "day"])
    )


def transform(raw_files):
    hourly = load_hourly(raw_files)
    log.info("loaded %d hourly rows", hourly.height)

    validate(hourly)

    daily = aggregate_daily(hourly)
    log.info("aggregated to %d daily rows", daily.height)
    return daily