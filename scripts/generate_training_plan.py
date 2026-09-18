from __future__ import annotations

import sys
from pathlib import Path


sys.path.append(str(Path(__file__).resolve().parents[1]))

from garmin_training.planning import generate_training_plan


def main() -> None:
    output = generate_training_plan()
    print(f"Wrote markdown: {output}")
    print(f"Wrote JSON: {output.with_suffix('.json')}")


if __name__ == "__main__":
    main()
