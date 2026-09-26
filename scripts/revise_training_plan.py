from __future__ import annotations

import sys
import argparse
from pathlib import Path
from uuid import UUID


sys.path.append(str(Path(__file__).resolve().parents[1]))

from garmin_training.planning import revise_draft_plan, revise_accepted_session


def main() -> None:
    parser = argparse.ArgumentParser(description='Revise a draft week or one accepted session.')
    scope = parser.add_mutually_exclusive_group(required=True)
    scope.add_argument('--draft', type=UUID, help='Draft version ID: revise the whole editable week')
    scope.add_argument('--session', type=UUID, help='Accepted session ID: revise only this prescription')
    parser.add_argument('feedback', help='Describe the desired change')
    args = parser.parse_args()
    result = (revise_draft_plan(args.draft, args.feedback) if args.draft else
              revise_accepted_session(args.session, args.feedback))
    print(f"Created draft plan version {result.version_number}: {result.version_id}")
    if result.export_warning:
        print(result.export_warning)
    else:
        print(f"Wrote markdown: {result.markdown_path}")
        print(f"Wrote JSON: {result.json_path}")


if __name__ == "__main__":
    main()
