from __future__ import annotations

import sys
from pathlib import Path


sys.path.append(str(Path(__file__).resolve().parents[1]))

from garmin_training.planning import format_plan_review, review_training_plan


def main() -> None:
    plan_path = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    review = review_training_plan(plan_path)
    print(format_plan_review(review), end="")


if __name__ == "__main__":
    main()
