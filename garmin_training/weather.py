from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

import pandas as pd


PROCESSED = Path("data/processed")
DEFAULT_RUNS_INPUT = PROCESSED / "running_model_table.csv"
DEFAULT_OUTPUT = PROCESSED / "run_weather_context.csv"

WEATHER_URL = "https://archive-api.open-meteo.com/v1/archive"
AIR_QUALITY_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"

WEATHER_HOURLY_FIELDS = [
    "temperature_2m",
    "apparent_temperature",
    "relative_humidity_2m",
    "dew_point_2m",
    "precipitation",
    "rain",
    "wind_speed_10m",
    "wind_gusts_10m",
    "weather_code",
    "surface_pressure",
]

AIR_QUALITY_HOURLY_FIELDS = [
    "pm2_5",
    "pm10",
    "nitrogen_dioxide",
    "ozone",
    "european_aqi",
]


@dataclass(frozen=True)
class LocationRequest:
    location_key: str
    latitude: float
    longitude: float
    start_date: str
    end_date: str


def fetch_open_meteo_json(url: str, params: dict[str, str | float]) -> dict:
    request_url = f"{url}?{urlencode(params)}"
    with urlopen(request_url, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def _normalize_location_name(value: object) -> str | None:
    if pd.isna(value):
        return None
    text = str(value).strip()
    return text or None


def _make_location_key(row: pd.Series) -> str:
    location_name = _normalize_location_name(row.get("locationName"))
    if location_name:
        return location_name
    return f"{row['startLatitude']:.3f},{row['startLongitude']:.3f}"


def select_gps_runs(runs: pd.DataFrame) -> pd.DataFrame:
    required = {"activityId", "start_time_local", "startLatitude", "startLongitude"}
    missing = required - set(runs.columns)
    if missing:
        raise KeyError(f"Runs input is missing weather enrichment columns: {sorted(missing)}")

    gps_runs = runs.copy()
    gps_runs["start_time_local"] = pd.to_datetime(gps_runs["start_time_local"], errors="coerce")
    gps_runs["startLatitude"] = pd.to_numeric(gps_runs["startLatitude"], errors="coerce")
    gps_runs["startLongitude"] = pd.to_numeric(gps_runs["startLongitude"], errors="coerce")

    gps_runs = gps_runs[
        gps_runs["start_time_local"].notna()
        & gps_runs["startLatitude"].notna()
        & gps_runs["startLongitude"].notna()
    ].copy()
    gps_runs["weather_location_key"] = gps_runs.apply(_make_location_key, axis=1)
    gps_runs["weather_hour_local"] = gps_runs["start_time_local"].dt.floor("h")
    return gps_runs


def build_location_requests(runs: pd.DataFrame) -> list[LocationRequest]:
    gps_runs = select_gps_runs(runs)
    requests = []

    for location_key, group in gps_runs.groupby("weather_location_key", sort=True):
        requests.append(
            LocationRequest(
                location_key=str(location_key),
                latitude=float(group["startLatitude"].median()),
                longitude=float(group["startLongitude"].median()),
                start_date=str(group["start_time_local"].dt.date.min()),
                end_date=str(group["start_time_local"].dt.date.max()),
            )
        )

    return requests


def hourly_json_to_frame(payload: dict, location_key: str, prefix: str = "") -> pd.DataFrame:
    hourly = payload.get("hourly") or {}
    if "time" not in hourly:
        raise ValueError(f"Open-Meteo response for {location_key} does not include hourly time data")

    frame = pd.DataFrame(hourly)
    frame["weather_hour_local"] = pd.to_datetime(frame["time"], errors="coerce")
    frame = frame.drop(columns=["time"])
    if prefix:
        rename_map = {
            column: f"{prefix}{column}"
            for column in frame.columns
            if column != "weather_hour_local"
        }
        frame = frame.rename(columns=rename_map)

    frame["weather_location_key"] = location_key
    return frame


def fetch_location_weather(
    request: LocationRequest,
    fetch_json=fetch_open_meteo_json,
) -> pd.DataFrame:
    base_params = {
        "latitude": request.latitude,
        "longitude": request.longitude,
        "start_date": request.start_date,
        "end_date": request.end_date,
        "timezone": "auto",
    }

    weather_payload = fetch_json(
        WEATHER_URL,
        {**base_params, "hourly": ",".join(WEATHER_HOURLY_FIELDS)},
    )
    air_payload = fetch_json(
        AIR_QUALITY_URL,
        {**base_params, "hourly": ",".join(AIR_QUALITY_HOURLY_FIELDS)},
    )

    weather = hourly_json_to_frame(weather_payload, request.location_key)
    air = hourly_json_to_frame(air_payload, request.location_key)

    merged = weather.merge(
        air,
        on=["weather_location_key", "weather_hour_local"],
        how="outer",
        validate="one_to_one",
    )
    merged["api_timezone"] = weather_payload.get("timezone")
    merged["api_elevation_m"] = weather_payload.get("elevation")
    merged["api_latitude"] = weather_payload.get("latitude")
    merged["api_longitude"] = weather_payload.get("longitude")
    return merged


def fetch_weather_for_runs(
    runs: pd.DataFrame,
    fetch_json=fetch_open_meteo_json,
) -> pd.DataFrame:
    requests = build_location_requests(runs)
    frames = [fetch_location_weather(request, fetch_json=fetch_json) for request in requests]
    if not frames:
        return pd.DataFrame(columns=["weather_location_key", "weather_hour_local"])
    return pd.concat(frames, ignore_index=True).sort_values(
        ["weather_location_key", "weather_hour_local"]
    )


def enrich_runs_with_weather(
    runs: pd.DataFrame,
    fetch_json=fetch_open_meteo_json,
) -> pd.DataFrame:
    gps_runs = select_gps_runs(runs)
    weather = fetch_weather_for_runs(gps_runs, fetch_json=fetch_json)

    enriched = gps_runs.merge(
        weather,
        on=["weather_location_key", "weather_hour_local"],
        how="left",
        validate="many_to_one",
    )
    return enriched.sort_values("start_time_local").reset_index(drop=True)


def build_run_weather_context(
    runs_input: Path = DEFAULT_RUNS_INPUT,
    output: Path = DEFAULT_OUTPUT,
    fetch_json=fetch_open_meteo_json,
) -> pd.DataFrame:
    runs = pd.read_csv(runs_input)
    enriched = enrich_runs_with_weather(runs, fetch_json=fetch_json)
    output.parent.mkdir(parents=True, exist_ok=True)
    enriched.to_csv(output, index=False)
    return enriched
