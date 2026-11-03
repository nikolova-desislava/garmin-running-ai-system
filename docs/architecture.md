# RunSage architecture and authority boundaries

The core is a single-user Python application with a Streamlit UI. PostgreSQL holds
profiles, goals, requests, immutable plan versions, outcomes, assistant runs and
historical proposals (inactive). The offline demo uses a separate synthetic SQLite file.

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
answer, then persist a conversation and a frozen evidence trail. No database
transaction spans a model call. The active graph has no candidate-building or proposal-
persistence nodes. The provider router schema exposes explanation actions only.

Routing receives athlete/schedule/feedback/exercise facts without the bulky four-week
decision trace. Answers retain detailed context. Pydantic
output contracts, bounded repair, citation-ID checks, persisted usage and failure
diagnostics make behavior inspectable. Typed memory and exact message/run links
avoid repeated clarification and stale conversation replay.

`evidence_rag.py` splits curated Markdown at headings, fingerprints passages and ranks
them with word and character TF-IDF. Exact saved-policy links provide separate evidence
lineage. Personal records never enter the corpus. Retrieval does not prove that a
generated claim follows from a passage.

`explanation_content.py` attaches exact catalogue descriptions and running-template
notes after planning. These descriptors do not participate in selection or dose rules.
The composer records its actual filtering/ordering basis without changing its choices.
`evidence_trail.py` freezes saved facts, decision status, rule claims and cited passages
with source hashes in the assistant run and message. Research notes are labelled as
authored summaries, not verbatim primary-source quotes. An unavailable/changed current
source cannot silently replace the saved excerpt.

Legacy candidate helpers and historical records are retained, but
`accept_assistant_proposal` rejects all acceptance calls. Manual edits and the existing
planner acceptance lifecycle remain unchanged. Symptom assessment is no longer routed.

## Evaluation and operations

Offline tests and retrieval comparisons require no external calls. The live smoke
runner uses the same graph/adapter on synthetic state, a durable attempted-request
ledger, and SDK retries disabled. Mechanical checks and qualitative review remain
separate. Langfuse is optional and disabled by the demo/evaluator.

Historical Garmin processing, reporting and prediction are separate from planning.
Future integration must preserve observed data, policy calculations, retrieved
evidence and model interpretation as distinct sources of authority.
