from __future__ import annotations

import argparse
import subprocess
import sys


STEPS = [
    "scripts/build_clean_tables.py",
    "scripts/classify_runs_from_fit.py",
    "scripts/build_running_modeling_table.py",
    "scripts/build_running_features_table.py",
    "scripts/train_v1_running_model.py",
]

WEATHER_STEP = "scripts/enrich_run_weather_context.py"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the Garmin training data pipeline.")
    parser.add_argument(
        "--with-weather",
        action="store_true",
        help="Also fetch Open-Meteo weather and air-quality context for GPS runs.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    steps = STEPS + ([WEATHER_STEP] if args.with_weather else [])

    for step in steps:
        print(f"\n=== {step} ===", flush=True)
        subprocess.run([sys.executable, step], check=True)


if __name__ == "__main__":
    main()
