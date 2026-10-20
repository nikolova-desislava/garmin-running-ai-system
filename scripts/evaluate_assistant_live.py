"""Opt-in synthetic Luna smoke run. Budget includes all provider attempts/retries."""
import argparse
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--ledger', type=Path, required=True, help='Reuse this ledger across retries/restarts')
    parser.add_argument('--max-calls', type=int, default=10, choices=range(1, 21))
    parser.add_argument(
        '--suite',
        choices=('smoke', 'release', 'unknown_actuals', 'communication', 'selection'),
        default='smoke',
    )
    parser.add_argument('--allow-paid', action='store_true', help='Explicitly authorize provider calls')
    args = parser.parse_args()
    if not args.allow_paid:
        parser.error('Paid calls require --allow-paid; use scripts/evaluate_assistant.py for offline evaluation')
    args.output_dir.mkdir(parents=True, exist_ok=False)
    # Never export synthetic content to another paid/hosted service.
    os.environ['ASSISTANT_LANGFUSE_ENABLED'] = 'false'
    from dotenv import load_dotenv
    from openai import OpenAI
    from garmin_training.demo import create_demo_workspace
    from garmin_training.assistant_live_evaluation import RequestBudget, run_live_smoke
    load_dotenv()
    engine, factory, start = create_demo_workspace(args.output_dir / 'synthetic.sqlite')
    try:
        with OpenAI(max_retries=0, timeout=60) as sdk:
            budget = RequestBudget(sdk, args.ledger, maximum=args.max_calls)
            report = run_live_smoke(factory, start, budget, output=args.output_dir / 'results.json', suite=args.suite)
            return int(bool(report['unattempted_cases']) or any(
                row['status'] != 'completed' or not row['state_integrity_pass'] for row in report['turns']))
    finally:
        engine.dispose()


if __name__ == '__main__':
    raise SystemExit(main())
