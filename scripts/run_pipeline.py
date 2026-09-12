from __future__ import annotations

import subprocess
import sys


STEPS = [
    "scripts/build_clean_tables.py",
    "scripts/classify_runs_from_fit.py",
    "scripts/build_running_modeling_table.py",
    "scripts/build_running_features_table.py",
    "scripts/train_v1_running_model.py",
]


for step in STEPS:
    print(f"\n=== {step} ===", flush=True)
    subprocess.run([sys.executable, step], check=True)
