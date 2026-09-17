from __future__ import annotations

"""Contracts for weather enrichment.

These tests mock the Open-Meteo calls so weather enrichment stays reproducible
and the test suite does not require network access.
"""

import pandas as pd

from garmin_training.weather import (
    AIR_QUALITY_URL,
    WEATHER_URL,
    build_location_requests,
    enrich_runs_with_weather,
    fetch_location_weather,
)


def sample_runs() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "activityId": [1, 2, 3],
            "locationName": ["Sofia", "Sofia", "Vienna"],
            "start_time_local": [
                "2025-06-01 08:20:00",
                "2025-06-02 09:10:00",
                "2025-06-01 07:35:00",
            ],
            "startLatitude": [42.7, 42.71, 48.2],
            "startLongitude": [23.3, 23.31, 16.37],
        }
    )


def fake_fetch_json(url: str, params: dict) -> dict:
    assert params["timezone"] == "auto"
    assert "latitude" in params
    assert "longitude" in params

    if url == WEATHER_URL:
        return {
            "timezone": "Europe/Sofia",
            "elevation": 596,
            "latitude": params["latitude"],
            "longitude": params["longitude"],
            "hourly": {
                "time": ["2025-06-01T08:00", "2025-06-02T09:00"],
                "temperature_2m": [21.0, 24.0],
                "apparent_temperature": [22.0, 25.5],
                "wind_speed_10m": [5.0, 7.0],
            },
        }

    if url == AIR_QUALITY_URL:
        return {
            "hourly": {
                "time": ["2025-06-01T08:00", "2025-06-02T09:00"],
                "pm2_5": [8.0, 11.0],
                "european_aqi": [25, 34],
            },
        }

    raise AssertionError(f"Unexpected URL: {url}")


def test_build_location_requests_groups_runs_by_location() -> None:
    requests = build_location_requests(sample_runs())

    assert [request.location_key for request in requests] == ["Sofia", "Vienna"]
    sofia = requests[0]
    assert sofia.start_date == "2025-06-01"
    assert sofia.end_date == "2025-06-02"
    assert round(sofia.latitude, 3) == 42.705
    assert round(sofia.longitude, 3) == 23.305


def test_fetch_location_weather_combines_weather_and_air_quality() -> None:
    request = build_location_requests(sample_runs())[0]
    weather = fetch_location_weather(request, fetch_json=fake_fetch_json)

    assert {"temperature_2m", "apparent_temperature", "pm2_5", "european_aqi"} <= set(weather.columns)
    assert weather["weather_location_key"].eq("Sofia").all()
    assert weather["api_elevation_m"].eq(596).all()


def test_enrich_runs_with_weather_matches_by_location_and_local_hour() -> None:
    enriched = enrich_runs_with_weather(sample_runs(), fetch_json=fake_fetch_json)

    sofia_rows = enriched[enriched["locationName"].eq("Sofia")].sort_values("activityId")
    assert sofia_rows["temperature_2m"].tolist() == [21.0, 24.0]
    assert sofia_rows["pm2_5"].tolist() == [8.0, 11.0]
    assert "weather_hour_local" in enriched.columns
    assert enriched["activityId"].is_unique
