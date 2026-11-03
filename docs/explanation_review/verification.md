# Explanation implementation verification

Date: 2026-11-03. Python 3.12, temporary environment using pinned development requirements.

## Passing checks

- **1,035 tests passed** in 156.95 seconds. The command ran all tests except the five
  historical private/generated-data modules below. SQLite fixtures and Streamlit
  AppTest exercised planning, persistence, feedback, targeting, explanation boundaries,
  evidence display and failures. No live provider was used.
- **32 baseline comparisons**: current and previously committed composer output matched
  after removing the added selection-reason metadata. Cases covered blueprint/archetype
  combinations and four rotation indices.
- Offline retrieval evaluation: 30 topic scenarios plus six exact-passage development
  annotations. Fifteen explanation-scope behavior cases were exported as an unscored
  review worksheet. These are engineering/development checks, not held-out clinical
  or live answer-quality evidence.
- Content inventory: all 34 exact exercise entries expose existing documented movement,
  muscle and source fields; all 23 running templates have authored structural content.
  Source presence is not a fresh independent verification of every underlying claim.
- Compilation and `git diff --check` passed.

```bash
OPENAI_API_KEY='' ASSISTANT_LANGFUSE_ENABLED=false python -m pytest \
  --ignore=tests/test_processed_data_contracts.py \
  --ignore=tests/test_feature_contracts.py \
  --ignore=tests/test_join_and_classification_contracts.py \
  --ignore=tests/test_model_artifact_contracts.py \
  --ignore=tests/test_report_artifact_contracts.py --tb=short

python scripts/evaluate_assistant.py --output-dir artifacts/explanation-offline-2026-11-03
```

The original broader runs caught an outdated UI expectation after the deterministic
missing-reason fallback was added, and two legacy setup-failure tests depending on
developer API setup. The UI expectation was updated to the new behavior. The legacy
tests now use a stub provider with no network path so they reach the intended failing
setup steps. The final broader run above passed after those corrections.

## Pending review

[Five examples](review.md) are explicitly model-free synthetic drafts. Their complete
frozen facts/rules/passages and coverage inventory are in [examples.json](examples.json).
Review usefulness, factual accuracy, missing-rationale handling and source applicability.
New live-model testing needs a separately agreed call budget. No paid call was made.

No real application database was opened or modified. No migration, PostgreSQL-specific
verification, external browser run, hosted CI, publication or deployment was performed.
React, reports, imports and adaptation remain outside this implementation.
