# Evidence-grounded planning assistant

Updated: 2026-10-14. Status: contextual assistant v3 with Phase 1 reliability fixes
and an initial budgeted live smoke evaluation. Independent quality review remains
pending; see [results and limitations](assistant_evaluation_results.md). Release scope is tracked in
[the v1.0 checklist](v1_release_plan.md).

The shared assistant panel in Training and Plan discusses the selected week or workout, including an unaccepted plan preview. It reads
current typed application state, retrieves passages from the reviewed local evidence
corpus, and returns structured answers with source references and limitations. It can
also propose a bounded exercise substitution, a reviewed session reduction, or a swap
between remaining workouts. A proposal changes nothing until the user accepts it.

## Authority and flow

Prompt version `planning-assistant-v3.2` keeps routing context focused on saved
facts, goals, exercises, calendar and feedback. Detailed outlook rationale and claim
records remain available to answer and candidate-selection calls. This avoids
duplicating the full rationale in routing; it does not change training policies.
Confirmed usable equipment is distinguished from unavailable equipment. Before
building substitution candidates, the service now checks whether the current
catalogue exercise already supports the requested equipment; if so, it explains
that no replacement is needed and creates no proposal.
For symptom guidance, the orchestration asks at most one consolidated safety
clarification. A semantically valid execution/steps answer is normalized to the
workout-adjustment UI shape before considering a paid repair; its wording and claims
are not rewritten, and invalid citations still require correction.

```mermaid
flowchart LR
    UI[Training or Plan assistant panel] --> G[Bounded LangGraph]
    G --> C[Typed week and workout context]
    G --> R[Versioned local hybrid retrieval]
    G --> M[Structured model decision]
    M --> A[Grounded answer]
    M --> P[Python candidate pool]
    P --> V[Existing plan validation]
    V --> D[Pending proposal]
    D -->|explicit acceptance| F[Fresh fingerprint check]
    F --> L[Existing versioned lifecycle]
```

PostgreSQL records remain authoritative. Conversation history is bounded context, not
a source of training facts. The graph re-reads the week on every turn, and no database
transaction spans a model call. Model output may route a request, write an explanation,
or select an existing candidate ID; it cannot invent a persisted workout change.

`assistant_context.py` exposes current accepted sessions, goals, recovery observations,
outcomes, exact catalogue matches, provenance IDs, missing-data statements and a stable
source fingerprint. Planned quantities and explicit actual quantities remain separate.
The context includes the factual cutoff, saved weekly targets (Auto remains null),
calendar validation/progress, and the existing athlete-state projection of future
commitments. Explicit lineage and request IDs identify overlapping representations;
these must not be summed as separate training. Named Other/recurring commitments
remain visible in the selected week. Guided-plan goals are the plan's own priorities;
separately saved long-term goals remain available as `saved_goals`.

`assistant_rationale.py` resolves saved `outlook_session_links` to original intentions.
It exposes intent, blueprint, selection reasons, decisions, dose and original prescription.
No date/name similarity creates a rationale link. Prescription differences are labelled
changed; missing historical links stay unavailable. The original four-week strategy and
baseline/benchmark provenance remain distinct from today's accepted week. Existing
catalogue muscle, goal, combination and qualitative demand tags are reused. The audit
reports overlap, adjacent planned lower-body demand and unknown load/effort without
changing training policies or claiming measured fatigue.

`planning_claims.py` adds a read-only qualification layer over those saved decisions.
Claims are labelled as an evidence-supported principle, evidence-informed application,
application heuristic, user preference, deterministic calculation, constraint or unknown.
Evidence-qualified claims must have explicit source references, every reference must resolve,
and each mapping checks topic terms in the linked reviewed passages. Exact exercise choices,
rotation, repetitions, pace prescriptions and progression arithmetic remain heuristics or
calculations unless the source supports that exact claim. This layer does not change a workout.

Preview contexts use deterministic preview-only identities. The graph rejects adjustment
routes for previews. Conversation keys include fingerprint, week and workout. Accepted
context is re-read before every call; stale UI context is rejected, and old model history
is cleared when facts change. Guided-plan adjustment acceptance retains rationale metadata
separately from generation snapshots, which must not be reused as fresh validation inputs.
Cleared history stays cleared on subsequent turns. Each persisted assistant message
links to its exact run, so rapid turns with identical database timestamps do not
restore an older conversation memory. A new date, changed targets, or changed
commitments also invalidate a pending proposal's fingerprint.

`evidence_rag.py` chunks reviewed Markdown by heading, assigns stable passage and content
hashes, labels the source/access type, and uses word plus character TF-IDF. The normal
question retriever searches the curated `knowledge/evidence_sources/` notes. Two reviewed
policy audits under `docs/` are indexed only for exact `path#heading` lineage resolution so
their duplicate audit prose cannot reduce ordinary retrieval precision. It
returns an explicit unsupported result when evidence is too weak or a medical/clinical
request is outside the corpus. Personal records never enter the evidence index.

The graph retrieves exact sources attached to saved planning claims before adding general
hybrid retrieval results. A passage ID check confirms source availability, not semantic claim
entailment; answer quality still needs human review.

`assistant_safety.py` defines a deterministic boundary for symptom-aware workout questions.
Normal walking, swelling and sudden injury are requested together when missing. Recorded gait
impact, swelling, sudden injury, rest pain or ordinary-activity pain puts assessment before the
planned workout. With no recorded red flags the assistant may discuss conservative workout
handling, but it cannot diagnose, prescribe rehabilitation or silently change the plan.

Assistant run state now retains typed facts, the active intent, already-requested slots and the
clarification count for the current context fingerprint. A clarification must name unresolved
slots. Once the facts are supplied—or one blocking clarification has already occurred—the graph
resumes the intended answer instead of asking the same question again. New intents receive a
fresh clarification allowance.

The response adapter follows the [OpenAI structured-output guidance](https://developers.openai.com/api/docs/guides/structured-outputs):
call with a strict JSON schema, inspect completion/refusal status before parsing, and record
usage even for incomplete results. Answers allow 5,000 output tokens; route/selection allow
1,800. Truncated or invalid results receive one concise retry per structured call. Refusals
and non-token failures are not retried. The separate existing citation repair remains bounded
to one additional answer request. Failed turns retain provider attempt diagnostics locally;
the UI displays a friendly error and leaves the saved prescription available.

`planning_assistant.py` defines the LangGraph flow and persists threads, runs, concise
tool traces, measured token usage, failures and proposals. One citation repair is
allowed; unavailable citation IDs fail closed. Hosted Langfuse export is opt-in through
`ASSISTANT_LANGFUSE_ENABLED=true`, and defaults to synthetic runs only. It exports
identifiers rather than health or conversation content.

`assistant_adjustments.py` builds candidates in Python:

- substitutions require an exact saved exercise and an exact catalogue match, preserve
  at least one movement pattern, and apply saved exercise/equipment exclusions;
- limited-time and ordinary-fatigue variants only alter catalogue-matched accessories
  and retain at least 12 known sets;
- weekly changes swap two remaining editable generated sessions and re-run plan and
  same-day validation against current commitments and explicit actual training,
  deduplicating links and respecting manual exclusions on the affected dates;
- past, fixed, linked and recorded work is protected, including feedback inherited
  through a previous plan version; unsupported edits return an explanation;
- stale proposals expire, and repeated acceptance returns the already accepted version.

Acceptance takes the existing plan-level lock, checks the current fingerprint and
adjustment-policy version, and rechecks editable scope and schedule constraints.
These are integrity checks, not new training prescriptions or an optimizer.

This is a narrow local policy. Shared movement patterns do not prove identical loading,
and planned demand is not measured fatigue. Pain, illness, rehabilitation and medical
questions are outside ordinary-fatigue adjustment.

## User workflow

Apply the schema and start the existing app:

```bash
alembic upgrade head
streamlit run streamlit_app.py
```

Click a calendar workout to open a large focused workspace. The prescription and visible
**Training assistant** share the dialog, while the calendar keeps its full page width. Plan
shows the same visible assistant below the selected week's details. Plan supports both
unaccepted previews and accepted plans; choose a particular workout or the week's strategy.
**Explain workout / Explain progression**, **Show evidence**, **Adapt today / Check plan** and
the conversation input make calls only when submitted. There is no separate Assistant tab.
Answers show saved-plan context
and expandable sources. Supported changes appear as pending proposal cards with
**Accept change** and **Keep current plan**. Acceptance creates a new accepted version;
it never records workout completion.

Completion and feedback share one entry point. Calendar drag and drop is the primary ordinary
rescheduling interaction; Edit retains a date field as an accessible fallback. The separate
Move and legacy one-session AI revision controls were removed from this workspace. When
completing a workout, users may add actual duration, actual distance, a short
interval description, and whether it felt easier, as expected, or harder. All fields
are optional. The system never copies prescribed distance or interval quantities into
actuals. These facts are available to athlete-state and assistant context without a
Garmin or Strava connection.
Completing a linked calendar request also reuses the accepted workout's outcome
when a different week is globally active. It does not create a second direct
completion record or silently reactivate the older week.

The assistant requires `OPENAI_API_KEY` only when a user submits a chat question. The
model defaults to `OPENAI_ASSISTANT_MODEL`, then `OPENAI_MODEL`, then `gpt-6-luna`.
Ordinary calendar, planning, feedback and reports continue to work without an API key.

## Evaluation and limits

Run the offline retrieval comparison without a model, database or network call:

```bash
python scripts/evaluate_assistant.py --output-dir /tmp/runsage-assistant-eval
```

The frozen set has 30 development/held-out retrieval cases plus 15 explanation,
conversation, adjustment, weekly and safety review cases. Retrieval compares lexical,
character and hybrid methods and measures support classification and annotated-term
relevance at five. The script emits a blank human-review worksheet; it does not turn
unreviewed cases into model passes. Synthetic graph tests cover routing, citation repair,
durable traces, pending proposal behavior, stale/explicit acceptance and duplicate
acceptance.

A paid live-model evaluation and human review of explanations and candidate selection
remain necessary before claiming model quality. The local app has a durable audit log
but no multi-user authorization boundary, hosted deployment, background cancellation,
or public-demo isolation. Those are deployment work rather than hidden properties of
this local v2.

## V3 verification

Synthetic model tests reproduce a structured response ending mid-string, confirm status is
checked before parsing, and verify one concise retry. Context tests cover explicit outlook
links, saved slot assignments, changed prescriptions, factual completions with unknown actual
quantities, stale fingerprints, history reset, preview read-only behavior and guided-plan
adjustment acceptance. A frozen symptom conversation verifies that resolved walking, swelling
and injury facts are not requested again and that no proposal is created. The browser harness
exercises an assistant answer inside Plan preview, acceptance into the calendar, and an
accepted-workout answer in Training. Live answer quality remains unclaimed until the 15-case
human worksheet is scored.
