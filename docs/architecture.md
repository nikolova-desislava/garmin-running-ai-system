# RunSage architecture and authority boundaries

The core is a single-user Python application with a Streamlit UI. PostgreSQL holds
profiles, goals, requests, immutable plan versions, outcomes, assistant runs and
pending proposals. The offline demo uses a separate synthetic SQLite file.

## Planning

`athlete_state.py` projects self-reported baseline, explicit completed quantities,
recovery and future commitments with provenance and a cutoff. Completion status alone
does not imply prescribed distance was covered. Request links and version lineage
resolve duplicates; dates and names are not identity keys.

`plan_workflow.py` orchestrates the existing running and gym builders. Four weeks is
a rolling horizon, not proof of a physiological block or improved fitness. Preview
is read-only. Acceptance saves four ordinary weekly versions in one transaction;
edits preserve lineage and recorded history.

## Assistant

`planning_assistant.py` runs a bounded LangGraph: load context, route, retrieve,
answer or build/select candidates, then persist a pending proposal. No database
transaction spans a model call. The model cannot supply arbitrary executable changes.

Routing receives athlete/schedule/feedback/exercise facts without the bulky four-week
decision trace. Answers and candidate selection retain detailed context. Pydantic
output contracts, bounded repair, citation-ID checks, persisted usage and failure
diagnostics make behavior inspectable. Typed memory and exact message/run links
avoid repeated clarification and stale conversation replay.

`evidence_rag.py` splits curated Markdown at headings, fingerprints passages and ranks
them with word and character TF-IDF. Exact saved-policy links provide separate evidence
lineage. Personal records never enter the corpus. Retrieval does not prove that a
generated claim follows from a passage.

`assistant_adjustments.py` owns admissible alternatives. Acceptance checks the current
fingerprint, policy version and protected scope before using the existing lifecycle.
The user approves changes. These checks do not prove physiological optimality or
comprehensively verify every possible concurrent write.

## Evaluation and operations

Offline tests and retrieval comparisons require no external calls. The live smoke
runner uses the same graph/adapter on synthetic state, a durable attempted-request
ledger, and SDK retries disabled. Mechanical checks and qualitative review remain
separate. Langfuse is optional and disabled by the demo/evaluator.

Historical Garmin processing, reporting and prediction are separate from planning.
Future integration must preserve observed data, policy calculations, retrieved
evidence and model interpretation as distinct sources of authority.
