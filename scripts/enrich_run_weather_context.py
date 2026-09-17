from __future__ import annotations

import sys
from pathlib import Path


sys.path.append(str(Path(__file__).resolve().parents[1]))

from garmin_training.weather import DEFAULT_OUTPUT, DEFAULT_RUNS_INPUT, build_run_weather_context


def main() -> None:
    enriched = build_run_weather_context()
    matched_weather = enriched["temperature_2m"].notna().sum() if "temperature_2m" in enriched else 0
    matched_air_quality = enriched["pm2_5"].notna().sum() if "pm2_5" in enriched else 0

    print(f"Wrote {DEFAULT_OUTPUT}: {enriched.shape[0]} rows, {enriched.shape[1]} columns")
    print(f"Input: {DEFAULT_RUNS_INPUT}")
    print(f"Rows with hourly weather: {matched_weather}")
    print(f"Rows with hourly air quality: {matched_air_quality}")


if __name__ == "__main__":
    main()
