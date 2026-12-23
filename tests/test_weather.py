import contextlib
import json
import sqlite3
from datetime import date
import polars as pl
import pytest

from weather.extract import Retriable, retry
from weather.load import write_sqlite
from weather.transform import transform


def write_raw(tmp_path, city, times, temps, rains):
    path = tmp_path / f"{city.lower()}.json"
    payload = {
        "hourly": {
            "time": times,
            "temperature_2m": temps,
            "precipitation": rains,
        }
    }
    path.write_text(json.dumps(payload), encoding="utf-8")
    return (city, path)


def test_transform_aggregates_daily(tmp_path):
    raw = [
        write_raw(
            tmp_path,
            "Berlin",
            [
                "2026-09-01T00:00",
                "2026-09-01T12:00",
                "2026-09-02T00:00",
            ],
            [10.0, 20.0, 15.0],
            [0.5, 1.5, 0.0],
        )
    ]

    daily = transform(raw)
    assert daily.height == 2

    day1 = daily.row(0, named=True)
    assert day1["city"] == "Berlin"
    assert str(day1["day"]) == "2026-09-01"
    assert day1["temp_min"] == 10.0
    assert day1["temp_max"] == 20.0
    assert day1["temp_mean"] == 15.0
    assert day1["rain_mm"] == 2.0


@pytest.mark.parametrize(
    "times, temps, rains, expected_error",
    [
        (
            ["2026-09-01T00:00", "2026-09-01T00:00"],
            [20.0, 21.0],
            [0.0, 0.0],
            "duplicate",
        ),
        (
            ["2026-09-01T00:00", "2026-09-01T01:00"],
            [20.0, None],
            [0.0, 0.0],
            "null temperature_2m",
        ),
        (
            ["2026-09-01T00:00", "2026-09-01T01:00"],
            [20.0, 99.0],
            [0.0, 0.0],
            "outside",
        ),
        (
            ["2026-09-01T00:00", "2026-09-01T01:00"],
            [20.0, 21.0],
            [0.0, None],
            "null precipitation",
        ),
        (
            ["2026-09-01T00:00", "2026-09-01T01:00"],
            [20.0, 21.0],
            [0.0, -1.5],
            "negative precipitation",
        ),
    ],
)
def test_transform_rejects_bad_data(tmp_path, times, temps, rains, expected_error):
    raw = [write_raw(tmp_path, "Austin", times, temps, rains)]
    with pytest.raises(ValueError, match=expected_error):
        transform(raw)


def test_retry_recovers_on_retriable_error(monkeypatch):
    monkeypatch.setattr("weather.extract.time.sleep", lambda _: None)
    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise Retriable("temporary 503")
        return "ok"

    assert retry(flaky, attempts=4, base_delay=0.5) == "ok"
    assert calls["n"] == 3


def test_retry_does_not_catch_non_retriable():
    calls = {"n": 0}

    def bad_request():
        calls["n"] += 1
        raise ValueError("HTTP 400")

    with pytest.raises(ValueError, match="HTTP 400"):
        retry(bad_request, attempts=4, base_delay=0.5)
    assert calls["n"] == 1


def test_write_sqlite_is_idempotent(tmp_path):
    db = tmp_path / "test.db"
    df = pl.DataFrame(
        {
            "city": ["Austin"],
            "day": [date(2026, 9, 1)],
            "temp_min": [20.0],
            "temp_max": [30.0],
            "temp_mean": [25.0],
            "rain_mm": [1.0],
        }
    )

    write_sqlite(df, db)
    write_sqlite(df, db)

    with contextlib.closing(sqlite3.connect(db)) as conn:
        count = conn.execute("SELECT COUNT(*) FROM daily_weather").fetchone()[0]
    assert count == 1