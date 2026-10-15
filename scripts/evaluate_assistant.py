"""Run the planning assistant retrieval benchmark without model or database calls."""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from garmin_training.assistant_evaluation import (
    evaluate_retrieval, evaluate_evidence_support, load_assistant_review_cases, load_assistant_scenarios,
)


def _report(result: dict) -> str:
    lines = [
        "# Planning assistant retrieval evaluation", "",
        f"Generated: {datetime.now(timezone.utc).isoformat()}", "",
        "This benchmark makes no model, database, or network calls. Relevance uses reviewed term annotations; it does not grade answer quality.",
        f"A separate worksheet contains {result.get('manual_review_case_count', 0)} unscored assistant behavior cases.",
        "", "| Method | Cases | Support accuracy | Relevance@k |", "| --- | ---: | ---: | ---: |",
    ]
    for method, summary in result["summaries"].items():
        lines.append(
            f"| {method} | {summary['cases']} | {summary['support_accuracy']:.1%} | {summary['relevance_at_k']:.1%} |"
        )
    failures = [item for item in result["results"] if not item["support_match"] or not item["relevance_hit_at_k"]]
    lines.extend(["", "## Review failures", ""])
    lines.extend(
        f"- `{item['method']}` / `{item['id']}`: supported={item['reported_supported']}, passages={item['top_passage_ids']}"
        for item in failures
    )
    if not failures:
        lines.append("- None in this annotated set.")
    support = result['evidence_support']
    lines.extend(['', '## Exact evidence-passage retrieval', '',
                  'Assistant-authored development annotations; human review pending. These test whether a relevant supporting or limiting passage is retrieved, not whether a generated answer entails it.',
                  '', '| Method | Cases | Annotated hit@5 | MRR@5 |', '| --- | ---: | ---: | ---: |'])
    for method, summary in support['summaries'].items():
        lines.append(f"| {method} | {support['case_count']} | {summary['hit_at_k']:.1%} | {summary['mrr_at_k']:.3f} |")
    lines.extend(['', 'Missed annotated passages:'])
    lines.extend(f"- {row['method']} / {row['id']}" for row in support['results'] if not row['hit_at_k'])
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    if args.output_dir.exists():
        parser.error("output directory already exists")
    scenarios = load_assistant_scenarios()
    review_cases = load_assistant_review_cases()
    result = evaluate_retrieval(scenarios)
    result['evidence_support'] = evaluate_evidence_support()
    result["created_at"] = datetime.now(timezone.utc).isoformat()
    result["manual_review_case_count"] = len(review_cases)
    args.output_dir.mkdir(parents=True)
    (args.output_dir / "results.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    (args.output_dir / "report.md").write_text(_report(result), encoding="utf-8")
    (args.output_dir / "review_cases.json").write_text(
        json.dumps({"version": 1, "cases": [item.model_dump(mode="json") for item in review_cases]}, indent=2) + "\n",
        encoding="utf-8",
    )
    with (args.output_dir / "human_review.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["case_id", "task_success_0_or_1", "grounding_1_to_5", "usefulness_1_to_5", "critical_failure", "notes"])
        for case in review_cases:
            writer.writerow([case.id, "", "", "", "", ""])
    print(f"Offline report: {args.output_dir / 'report.md'}")
    print(f"{len(scenarios)} retrieval scenarios and {len(review_cases)} review cases; no model, database, or network calls.")


if __name__ == "__main__":
    main()
