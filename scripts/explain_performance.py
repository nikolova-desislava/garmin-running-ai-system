from __future__ import annotations

import sys
from pathlib import Path


sys.path.append(str(Path(__file__).resolve().parents[1]))

from garmin_training.reports import generate_performance_report


def main() -> None:
    output = generate_performance_report()
    print(f"Wrote {output}")


if __name__ == "__main__":
    main()
