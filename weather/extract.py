import json
import logging
import time
from pathlib import Path
import requests

log = logging.getLogger("weather.extract")


class Retriable(Exception):
    """Custom exception for temporary errors that are safe to retry."""


def retry(func, attempts, base_delay):
    for attempt in range(1, attempts + 1):
        try:
            return func()
        except Retriable as e:
            if attempt == attempts:
                raise
            delay = base_delay * (2 ** (attempt - 1))
            log.warning("attempt %d/%d failed (%s), retrying in %.1fs", attempt, attempts, e, delay)
            time.sleep(delay)


def fetch_city(city, start, end, api_cfg):
    params = {
        "latitude": city["lat"],
        "longitude": city["lon"],
        "start_date": start,
        "end_date": end,
        "hourly": ",".join(api_cfg["hourly"]),
        "timezone": "UTC",
    }
    try:
        r = requests.get(api_cfg["base_url"], params=params, timeout=api_cfg["timeout"])
    except (requests.ConnectionError, requests.Timeout) as e:
        raise Retriable(e) from e

    if r.status_code == 429 or r.status_code >= 500:
        raise Retriable(f"HTTP {r.status_code}")

    r.raise_for_status()
    return r.json()


def extract(cfg, start=None, end=None, refresh=False):
    start = start or cfg["pipeline"]["start_date"]
    end = end or cfg["pipeline"]["end_date"]
    raw_dir = Path(cfg["paths"]["raw_dir"])
    raw_dir.mkdir(parents=True, exist_ok=True)

    outputs = []
    for city in cfg["cities"]:
        name = city["name"]
        path = raw_dir / f"{name.lower()}_{start}_{end}.json"

        if path.exists() and not refresh:
            log.info("using cached %s", path)
        else:
            log.info("fetching %s (%s to %s)", name, start, end)
            data = retry(
                lambda c=city: fetch_city(c, start, end, cfg["api"]),
                **cfg["retry"],
            )
            path.write_text(json.dumps(data), encoding="utf-8")
            log.info("saved %s", path)

        outputs.append((name, path))

    return outputs