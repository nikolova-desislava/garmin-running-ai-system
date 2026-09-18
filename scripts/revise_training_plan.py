from __future__ import annotations

import sys
from pathlib import Path


sys.path.append(str(Path(__file__).resolve().parents[1]))

from garmin_training.planning import revise_training_plan


def main() -> None:
    feedback = " ".join(sys.argv[1:]).strip()

    if not feedback:
        raise RuntimeError('Missing feedback. Example: python scripts/revise_training_plan.py "Add dance Friday at 18:00."')

    output = revise_training_plan(feedback)
    print(f"Wrote markdown: {output}")
    print(f"Wrote JSON: {output.with_suffix('.json')}")


if __name__ == "__main__":
    main()
