from __future__ import annotations

import sys
from pathlib import Path


sys.path.append(str(Path(__file__).resolve().parents[1]))

from garmin_training.agent import ask_agent


def main() -> None:
    args = sys.argv[1:]
    mode = "general"

    if "--mode" in args:
        mode_index = args.index("--mode")
        if mode_index + 1 >= len(args):
            raise RuntimeError("Missing value after --mode.")
        mode = args[mode_index + 1]
        args = args[:mode_index] + args[mode_index + 2 :]

    question = " ".join(args).strip()

    if not question:
        raise RuntimeError('Missing question. Example: python scripts/ask_agent.py --mode performance "What were my best runs?"')

    print(ask_agent(question, mode))


if __name__ == "__main__":
    main()
