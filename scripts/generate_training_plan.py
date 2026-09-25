from __future__ import annotations

import sys
from pathlib import Path


sys.path.append(str(Path(__file__).resolve().parents[1]))

from garmin_training.planning import generate_training_plan


def main() -> None:
    result = generate_training_plan()
    print(f"Created draft plan version {result.version_number}: {result.version_id}")
    if result.export_warning:
        print(result.export_warning)
    else:
        print(f"Wrote markdown: {result.markdown_path}")
        print(f"Wrote JSON: {result.json_path}")


if __name__ == "__main__":
    main()
