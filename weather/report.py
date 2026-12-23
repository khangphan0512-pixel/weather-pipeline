import contextlib
import sqlite3
from pathlib import Path

BASE_SQL = """
SELECT
    city,
    COUNT(*) AS days,
    ROUND(AVG(temp_mean), 1) AS avg_temp,
    ROUND(MAX(temp_max), 1) AS max_temp,
    ROUND(SUM(rain_mm), 1) AS total_rain,
    SUM(CASE WHEN rain_mm >= 1 THEN 1 ELSE 0 END) AS rainy_days
FROM daily_weather
{where_clause}
GROUP BY city
ORDER BY avg_temp DESC
"""


def _fmt(value, width):
    return f"{'N/A':>{width}}" if value is None else f"{value:>{width}.1f}"


def report(db_path, start=None, end=None):
    path = Path(db_path)
    params = []
    if start and end:
        where_clause = "WHERE day BETWEEN ? AND ?"
        params = [start, end]
    else:
        where_clause = ""

    query = BASE_SQL.format(where_clause=where_clause)
    with contextlib.closing(sqlite3.connect(path)) as conn:
        rows = conn.execute(query, params).fetchall()

    print(
        f"{'city':<10} {'days':>4} {'avg_c':>6} {'max_c':>6} {'rain_mm':>8} {'rainy_days':>10}"
    )
    print("-" * 49)
    for city, days, avg_temp, max_temp, total_rain, rainy_days in rows:
        print(
            f"{city:<10} {days:>4} {_fmt(avg_temp, 6)} {_fmt(max_temp, 6)} "
            f"{_fmt(total_rain, 8)} {rainy_days or 0:>10}"
        )