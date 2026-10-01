"""Offline RunSage planning baseline. No model calls or database connections.

Run from the repository root. Saved exports have no original snapshots and are
content-only observations. A manifest can associate outputs with frozen cases.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
from typing import Literal

from pydantic import BaseModel, ConfigDict, model_validator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from garmin_training.planning_evaluation import (
    EVALUATOR_VERSION, REVIEW_DIMENSIONS, assess_plan, digest, load_scenarios,
)
from garmin_training.plan_rendering import render_plan_markdown
from garmin_training.scheduling_policy import POLICY_VERSION


class Sample(BaseModel):
    model_config = ConfigDict(extra='forbid')
    id: str
    origin: Literal['saved_export', 'model_output', 'synthetic']
    scenario_id: str | None = None
    snapshot_sha256: str | None = None
    plan_path: str | None = None
    snapshot_path: str | None = None
    format: Literal['assembled', 'editable'] = 'assembled'
    generation_error: str | None = None
    model: str | None = None
    latency_seconds: float | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None

    @model_validator(mode='after')
    def check_source(self):
        if not self.id.strip():
            raise ValueError('Sample ID cannot be blank')
        if (self.plan_path is None) == (self.generation_error is None):
            raise ValueError('Supply exactly one of plan_path or generation_error')
        if self.scenario_id and self.snapshot_path:
            raise ValueError('Use a scenario OR a separate historical snapshot')
        if self.scenario_id and not self.snapshot_sha256:
            raise ValueError('Scenario outputs require the exported snapshot_sha256')
        for value in (self.latency_seconds, self.input_tokens, self.output_tokens):
            if value is not None and (value < 0 or not math.isfinite(value)):
                raise ValueError('Usage metrics must be finite and nonnegative')
        return self


def read_json(path):
    def invalid_constant(value):
        raise ValueError(f'Invalid JSON numeric constant: {value}')
    return json.loads(Path(path).read_text(), parse_constant=invalid_constant)


def file_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def sources():
    paths = [*sorted((ROOT / 'garmin_training').glob('*.py')),
             *sorted((ROOT / 'knowledge/workout_library').glob('*.yaml')),
             ROOT / 'evaluations/planning/scenarios.yaml',
             ROOT / 'docs/planning_evaluation.md', Path(__file__)]
    try:
        revision = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        revision = None
    return {'git_revision': revision, 'file_sha256': {str(p.relative_to(ROOT)): file_hash(p) for p in paths}}


def evaluate_sample(sample, base, cases):
    record = sample.model_dump()
    snapshot = None
    if sample.scenario_id:
        case = cases.get(sample.scenario_id)
        if case is None or sample.snapshot_sha256 != case['snapshot_sha256']:
            raise ValueError(f'{sample.id}: unknown scenario or changed snapshot hash')
        snapshot = case['snapshot']
    elif sample.snapshot_path:
        snapshot = read_json(base / sample.snapshot_path)
        record['snapshot_sha256'] = digest(snapshot)
    record['input_snapshot'] = snapshot
    if sample.generation_error is not None:
        record['assessment'] = {'structure': 'generation_failed', 'hard_constraints': 'not_evaluated',
                                'findings': [], 'metrics': {}, 'human_review': {}}
        return record, None
    path = base / sample.plan_path
    record['plan_path'] = str(path.resolve())
    record['artifact_sha256'] = file_hash(path)
    try:
        plan = read_json(path)
        if sample.format == 'editable':
            if snapshot is None:
                raise ValueError('Editable responses need their original snapshot')
            if snapshot.get('scheduling_policy') != POLICY_VERSION:
                raise ValueError('Cannot assemble an editable response with an obsolete/missing policy')
            from garmin_training.planner_output import PlanOutput
            plan = PlanOutput(snapshot).assemble(plan)
        record['assessment'] = assess_plan(plan, snapshot)
    except (ValueError, TypeError, KeyError, AttributeError) as error:
        plan = None
        record['assessment'] = {'structure': 'fail', 'hard_constraints': 'not_evaluated',
                                'findings': [{'code': 'unreadable_output', 'level': 'error',
                                              'session_index': None, 'message': str(error)}],
                                'metrics': {}, 'human_review': {}}
    return record, plan


def markdown_report(report):
    records = report['samples']
    lines = ['# Offline planning evaluation', '',
             f"Evaluator: `{report['evaluator_version']}` · {report['created_at']}", '',
             'No LLM or database calls were made. This is an offline assessment, not an acceptance decision.', '',
             '## Scenario coverage', '',
             '| Scenario | Split | Preflight | Expected result | Recorded model attempts |',
             '| --- | --- | --- | --- | --- |']
    for case in report['scenarios']:
        count = sum(r['scenario_id'] == case['id'] and r['origin'] == 'model_output' for r in records)
        expectation = case['preflight']['feasible'] == case['expected_feasible']
        lines.append(f"| {case['id']} | {case['split']} | {'feasible' if case['preflight']['feasible'] else 'blocked'} | {'matches' if expectation else 'MISMATCH'} | {count or 'pending'} |")
    lines.extend(['', 'Preflight matches test input feasibility only. Pending scenarios are not model passes.', '',
                  '## Saved output observations', '',
                  'Exports may be drafts, obsolete versions, or manual edits. Origin/model and acceptance state are not inferred from filenames.',
                  'No aggregate coaching score is calculated. Counts below include all supplied samples, including failures.', '',
                  '| Sample | Origin | Structure | Snapshot constraints | Review flags |',
                  '| --- | --- | --- | --- | --- |'])
    for row in records:
        a = row['assessment']
        reviews = sum(f['level'] == 'review' for f in a['findings'])
        label = row['id'].replace('|', '\\|').replace('\n', ' ')
        lines.append(f"| {label} | {row['origin']} | {a['structure']} | {a['hard_constraints']} | {reviews} |")
    findings = Counter(f['code'] for row in records for f in row['assessment']['findings'])
    observations = [s for row in records for s in row['assessment'].get('session_observations', [])]
    exercises = sum(row['assessment']['metrics'].get('exercise_count', 0) for row in records)
    matched = sum(row['assessment']['metrics'].get('exact_catalog_matches', 0) for row in records)
    lines.extend(['', '## Measurement coverage', '',
                  f'- Exact catalog matching: {matched}/{exercises} exercise entries.',
                  f'- Pattern checks conclusive: {sum(s["pattern_check"] != "unavailable" for s in observations)}/{len(observations)} sessions (only selected strength templates are supported).',
                  '- Goal alignment and explanation grounding: unscored pending human review and sufficient original context.',
                  '- Zero review flags does not mean a high-quality workout; inspect measurement coverage.',
                  '', '## Finding counts', ''])
    lines.extend(f'- `{key}`: {value}' for key, value in sorted(findings.items()))
    hashes = Counter(r.get('artifact_sha256') for r in records if r.get('artifact_sha256'))
    lines.extend(['', f'Identical duplicate artifacts: {sum(n - 1 for n in hashes.values())}. Do not treat versions or duplicates as independent trials.', '',
                  '## Next review', '',
                  'Use review_packet.md and human_review.csv for a small sample. Scores are blank until a person reviews them.',
                  'Unknown exercise names are matching gaps, not proof of bad exercise choices.',
                  'Set caps and spacing findings are catalog heuristics; verify warm-up versus working sets, context, and wording.',
                  'Goal alignment, prescription practicality, progression, unnecessary two-a-days, and explanation grounding require human review.',
                  'Synthetic fixtures test the evaluator; only recorded model outputs can establish a generation baseline.', ''])
    return '\n'.join(lines)


def run(plans_dir=None, manifest=None, output_dir=None):
    cases = load_scenarios()
    case_map = {case['id']: case for case in cases}
    inputs = []
    if plans_dir is not None:
        directory = Path(plans_dir).resolve()
        if not directory.is_dir():
            raise ValueError(f'Plan directory does not exist: {directory}')
        for path in sorted(directory.glob('*.json')):
            inputs.append((Sample(id=path.stem, origin='saved_export', plan_path=str(path)), ROOT))
    if manifest is not None:
        manifest = Path(manifest).resolve()
        data = read_json(manifest)
        if data.get('version') != 1:
            raise ValueError('Unsupported manifest version')
        inputs.extend((Sample.model_validate(row), manifest.parent) for row in data['samples'])
    if len({s.id for s, _ in inputs}) != len(inputs):
        raise ValueError('Sample IDs must be unique')
    assessed = [evaluate_sample(sample, base, case_map) for sample, base in inputs]
    report = {'evaluator_version': EVALUATOR_VERSION,
              'created_at': datetime.now(timezone.utc).isoformat(), 'source_manifest': sources(),
              'scenarios': cases, 'samples': [row for row, _ in assessed]}
    if output_dir is None:
        parent = ROOT / 'artifacts/evaluations'
        parent.mkdir(parents=True, exist_ok=True)
        output = Path(tempfile.mkdtemp(prefix='planning_', dir=parent))
    else:
        output = Path(output_dir).resolve()
        # Never overwrite an earlier baseline or a human review.
        output.mkdir(parents=True, exist_ok=False)
    (output / 'results.json').write_text(json.dumps(report, indent=2, allow_nan=False) + '\n')
    (output / 'report.md').write_text(markdown_report(report))
    (output / 'scenarios.json').write_text(json.dumps({'version': 1, 'scenarios': cases}, indent=2) + '\n')
    packet = ['# Human review packet', '',
              'Private output. Review 3–5 representative samples first. See docs/planning_evaluation.md for anchors.', '',
              'These are saved prescriptions, not verified performances or necessarily accepted plans.', '']
    for row, plan in assessed:
        packet.extend([f"## Sample: {row['id']}", '', f"Origin: {row['origin']}", ''])
        if row['scenario_id']:
            packet.extend([case_map[row['scenario_id']]['review'], ''])
        if row['input_snapshot'] is not None:
            packet.extend(['### Original frozen inputs', '', '```json',
                           json.dumps(row['input_snapshot'], indent=2), '```', ''])
        else:
            packet.extend(['Original inputs unavailable. Leave goal alignment and personalized explanation grounding unscored.', ''])
        packet.extend(f"- {f['code']}: {f['message']}" for f in row['assessment']['findings'])
        if plan is not None and row['assessment']['structure'] == 'pass':
            packet.extend(['', render_plan_markdown(plan), ''])
    (output / 'review_packet.md').write_text('\n'.join(packet))
    with (output / 'human_review.csv').open('w', newline='') as handle:
        writer = csv.writer(handle)
        writer.writerow(['sample_id', 'dimension', 'score_1_to_5_or_NA', 'evidence_and_comment'])
        for row, _ in assessed:
            if row['assessment']['structure'] == 'pass':
                for dimension in REVIEW_DIMENSIONS:
                    writer.writerow([row['id'], dimension, '', ''])
    return output, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plans-dir', type=Path, help='Read saved plan JSON exports (content-only; no snapshots inferred)')
    parser.add_argument('--manifest', type=Path, help='Explicit saved outputs, failures, provenance and optional input snapshots')
    parser.add_argument('--output-dir', type=Path, help='New output directory; must not already exist')
    args = parser.parse_args()
    try:
        output, report = run(args.plans_dir, args.manifest, args.output_dir)
    except (ValueError, OSError, KeyError) as error:
        parser.exit(2, f'Evaluation input error: {error}\n')
    print(f'Offline report: {output / "report.md"}')
    print(f'{len(report["scenarios"])} scenarios; {len(report["samples"])} saved outputs; no paid calls.')
    if any(c['preflight']['feasible'] != c['expected_feasible'] for c in report['scenarios']):
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
