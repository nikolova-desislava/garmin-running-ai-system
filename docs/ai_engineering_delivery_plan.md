# Evidence-grounded planning assistant — delivered contextual v2

Updated: 2026-10-10. Status: local contextual assistant v2 implemented; paid live-model and human
quality review remain. See [the implementation guide](planning_assistant.md) for the
delivered architecture, operation, evaluation and explicit limits.

## Product boundary and priority

The first RAG workout explainer is an initial release, not the complete assistant.
Assistant v1 is complete when a user can discuss a saved workout or week, get an
answer grounded in current records and supporting evidence, request a supported
adjustment, inspect a validated proposal, and accept it through the existing
calendar lifecycle. It must handle follow-up questions, missing evidence, changed
inputs and service failures without corrupting the plan.

Keep planning central. The delivered entry points are collapsed panels beside the selected
Training workout and Plan week. They support workout, week and four-week discussions while
the prescription remains visible. Unaccepted previews are read-only; accepted contexts can
prepare validated adjustments for explicit acceptance. Insights remains available;
new performance analysis and automatic imports are not release prerequisites.

This replaces the previous assistant-first/option-ranking-first sequence in this
file with **evidence → workout explanation → conversation → session adjustments
→ weekly planning choices → evaluated release**. Evaluation begins before model
implementation and continues throughout. Approved workout policies remain in
[the outlook plan](training_outlook_plan.md); this proposal does not change them.
The [import proposal](activity_import_adaptation_plan.md) remains deferred research.

## Definition of finished assistant v1

- Explain the actual workout, its recorded intent, exercise roles and relationship
  to current goals and the surrounding week, without inventing a design rationale.
- Retrieve supporting evidence and distinguish research findings, app heuristics
  and personal observations; acknowledge weak, conflicting or missing evidence.
- Answer practical execution questions within the reviewed evidence scope.
- Handle conversational follow-ups and ask a targeted clarification when needed.
- Propose compatible exercise substitutions and reviewed session adjustments for
  equipment, preference, limited time and ordinary reported fatigue.
- Compare valid remaining-week schedules against goals, preferences and dated
  recovery feedback; retain no-change as a legitimate result.
- Preview changes, preserve user-owned constraints and completed history, and write
  only after explicit UI acceptance with fresh validation.
- Remain usable with sparse manual feedback and no device connection.
- Provide a polished demo, reproducible evaluations, useful traces and honest limits.

This is a bounded planning assistant, not an autonomous coach or injury/medical
service. It does not establish improved fitness or physiologically optimal plans.

## Existing foundation and gaps

Verified in the repository:

- `plan_workflow.py` builds the guided four-week plan deterministically using the
  running trajectory and hybrid composer. `planning.py` retains separate legacy
  LLM generation/revision functions; those are not the guided plan's generator.
- `agent.py` currently uses a single context-based model call and keyword/tag
  retrieval from `knowledge/evidence_sources/sources.md`. Replace this narrowly;
  do not reuse stale generated Markdown as authoritative current athlete state.
- `athlete_state.py` provides dated facts, provenance, cutoff and unknowns.
- The exercise catalogue, workout blueprints, policy reviews and demand metadata
  provide reusable identities and compatibility checks. Demand bands are planning
  estimates, not measured fatigue or personalized recovery times.
- Feedback, recovery check-ins, protected outcomes, lineage, validation, stale-input
  checks and versioned acceptance already exist. Reuse them and their test harnesses.
- Evidence files include indexes and authored summaries as well as extracted notes.
  A URL or our summary is not proof that full source text was read or indexed.
- Existing feelings are strong/neutral/weak. Do not silently reinterpret old values
  as easier/as-expected/harder. Structured actual distance/pace/interval details need
  persistence work before they can be treated as facts; that work is not required
  to explain a prescription or use existing feedback.

## Architecture and authority

```mermaid
flowchart TD
    UI[Workout card or selected-week assistant] --> Agent[Bounded LangGraph workflow]
    Agent --> Context[Read current workout, goals, calendar and dated feedback]
    Agent --> RAG[Retrieve reviewed source passages]
    Agent --> Answer[Grounded answer, source links and limitations]
    Agent --> Options[Request supported session or schedule alternatives]
    Options --> Validate[Python composition and constraint checks]
    Validate --> Select[LLM compares valid options and explains tradeoffs]
    Select --> Preview[Concrete diff and explicit UI acceptance]
    Preview --> Fresh[Recheck current source fingerprint and authorization]
    Fresh --> Save[Existing versioned acceptance lifecycle]
```

The LLM chooses relevant tools, interprets the request, asks clarifying questions,
compares permitted alternatives and explains results. Python calculates quantities,
assembles candidates, validates constraints and persists accepted changes. Retrieval
supports claims; it never authorizes a new numerical workout rule or bypasses checks.

Proposed stack:

- **LangGraph** for explicit state transitions, bounded tool loops, checkpoints,
  clarification and pause/resume. Keep domain code independent of graph types.
  [Overview](https://docs.langchain.com/oss/python/langgraph/overview) and
  [interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts).
- **Pydantic** contracts for tool arguments, results, evidence references, candidate
  identities and final responses. Keep the existing model provider behind a small
  adapter. Pin reviewed dependency versions during implementation.
- **Retrieval:** keyword baseline, then lexical plus embedding retrieval if it
  improves our benchmark; reranking only if justified. Start with a small local
  index and stable source/chunk IDs, not a separate vector service by default.
  [Retrieval engineering reference](https://www.anthropic.com/engineering/contextual-retrieval).
- **Observability:** local redacted traces from the first call; proposed Langfuse
  integration for inspecting runs, latency, token use and cost. No hosted health-data
  tracing by default. [Documentation](https://langfuse.com/docs/observability/overview).
- **UI:** retain Streamlit. A thin FastAPI boundary for assistant runs/progress and
  proposals can be added during packaging, without migrating all screens. It is
  optional for local functional v1. [FastAPI features](https://fastapi.tiangolo.com/features/).

Use concise decision summaries and tool traces, not hidden chain-of-thought.
PostgreSQL training records remain authoritative; graph state owns run progress.
Conversation text cannot overwrite saved goals, recovery facts or workout outcomes.
No arbitrary SQL, Python execution or unrestricted filesystem tools for the agent.

## Delivery order

### 0. Define scope, cases and source audit — approximately 1 day

Freeze the first supported questions and synthetic fixtures: workout purpose,
exercise role, execution guidance, equipment substitution, short-on-time request,
tiredness clarification, weekly spacing and unsupported research claim.

Audit existing evidence provenance and choose a small initial corpus. Define
allowed claim types and a human grading rubric before tuning. Capture existing
keyword retrieval/context-only answers as baselines. Reserve held-out questions.

Exit: a reproducible baseline and source inventory, with three concrete demo tasks.

### 1. Build and evaluate the evidence retrieval layer — approximately 2–3 days

Store permitted original passages with source title, URL/DOI, publication/version,
source type, population, access level and stable passage IDs. Label our summaries
separately; do not claim full-text support from an abstract. Record the corpus build,
content hashes, chunking and embedding configuration so results are reproducible.
Preserve enough surrounding context to avoid dropping qualifications.

Index a curated collection for running sessions, strength, concurrent training,
recovery and relevant HYROX standards. Official race rules explain race requirements,
not the optimal training dose. Start narrow rather than ingesting hundreds of PDFs.
No live open-web crawling during a workout conversation.

Return relevant passages, metadata and applicability limits. Check exact terms with
lexical retrieval and paraphrases with embeddings; compare against the keyword
baseline. Handle unsupported, contradictory and out-of-scope queries explicitly.

Exit: relevant passages can be retrieved with inspectable provenance; retrieval
failures are measured separately from answer generation. An index alone is not
proof of faithful answers.

### 2. Deliver the workout explainer — approximately 2 days

Read the selected saved prescription, its actual recorded intent, plan goals and
nearby sessions through typed tools. Match catalogue IDs exactly. Retrieve evidence
only for claims requiring external support. Produce a concise explanation of purpose,
exercise roles, effort/format and limitations, with expandable source passages.

Separate three statements: what the saved plan says, what evidence supports, and
what the assistant infers. It may identify an unsupported choice or inconsistency;
it must not rationalize every workout as scientifically proven. An appropriate
response can explain a general role while saying the exact dose is an app heuristic.

UI: an explanation panel on the workout card, suggested questions and short answers.
No calendar writes. Persist explicit context references so an answer remains tied to
its workout/version; flag later changes rather than silently describing an old plan.

Exit: a useful first release that accurately explains running and strength/HYROX
workouts, cites support, and acknowledges unknowns. No modification tools yet.

### 3. Make it a conversational tool-using assistant — approximately 2 days

Use a bounded graph to route between current-state reads, evidence retrieval,
clarification and answers. Support follow-ups such as “what about the second
exercise?” and “how does that affect Saturday?” with explicit workout/week context.
Switching the selected workout must not retain the wrong session identity.

Initial tools: get workout/context, get week, get dated feedback/recovery, retrieve
evidence, and get compatible catalogue alternatives. Tools return minimal structured
records with provenance. Query personal facts from services, not a vector index.

Persist thread/run identifiers and a bounded conversation context. Re-read relevant
facts on each new request; a chat summary is not a source of truth. Save a preference
or a feedback observation only via an explicit confirmed operation. Existing manual
completion/reason entry remains available without calling the LLM.

Expose progress, cancellation and retry. Set limits on tool rounds, tokens, runtime
and repair attempts. Missing evidence produces a limited answer; a model/service
outage leaves ordinary planning usable. No DB transaction spans a model call.

Exit: follow-up and clarification scenarios work, invalid tool calls fail cleanly,
and the assistant cannot turn conversation or retrieved text into unauthorized writes.

### 4. Add validated session adjustments — approximately 3 days

Start with equipment/preference substitutions. Catalogue matching must preserve the
session's anchor role, approved exercise scope, equipment/exclusions and goals;
sharing a muscle tag does not establish equivalence. Generate a small set of valid
options in Python, then let the LLM compare and explain them.

Next add limited-time and ordinary-fatigue options. Review a small explicit adjustment
policy before enabling numerical set/rep changes. Do not invent a universal “reduce
by X percent” rule or infer that fewer reps is always the correct intervention.
A lighter option can intentionally differ from the baseline template; define and
validate that adjustment explicitly instead of bypassing existing minimums silently.
Pain/injury requests must not be treated as ordinary fatigue or trigger unsupported
rehabilitation prescriptions. Preserve a clear out-of-scope response.

Return structured proposals containing the source fingerprint, original session,
concrete replacement, policy checks, evidence references and unresolved questions.
The model selects an option; it cannot rewrite candidate quantities in its prose.

The UI shows before/after, rationale and Accept/Cancel. Recheck current state and
permissions on acceptance; persist once through the existing versioned lifecycle.
Completed/modified history stays protected. Interrupt resume, double clicks and
network retries must not create duplicate versions or apply a stale proposal.
Acceptance records a changed prescription, not completed training or actual metrics.

Exit: a full explain → ask → propose → inspect → accept journey works, and cancellation
or failures leave the original plan intact. This is the second useful release.

### 5. Complete planning support across the selected week — approximately 2–3 days

Support weekly explanations, priority tradeoffs and remaining-week rescheduling.
Initially generate two to four distinct validated arrangements of the same approved
sessions; do not regenerate the whole four-week plan for a local request. Keep
unrelated weeks and protected/manual/fixed records unchanged; check boundary days.

Compare alternatives using stated priorities, preferences, reported tiredness and
computed scheduling features. Separate measured/user-reported recovery from planned
session demand. No invented fatigue score, automatic fitness gains or assumption
that unrecorded training means rest. Counts remain exact where user-owned, and Auto
retains current semantics unless the user explicitly requests a different rhythm.

Show the recommendation, alternatives and calendar diff. No-change and clarification
are valid results. If no valid option exists, explain the blocking constraints; if
only one exists, do not manufacture alternatives. Retain the current plan when a
model fails. Reuse the same acceptance and stale-state boundary as stage 4.

Exit: the assistant handles both individual sessions and multi-goal weekly decisions.
Compare deterministic ordering and LLM selection on the same candidate pools, including
shuffled option order and paired goal/recovery cases. Keep AI selection optional if
its measured preference handling does not improve on the baseline.

### 6. Release hardening, evaluation and portfolio packaging — approximately 2–3 days

Run the accumulated integration/browser suite and a budgeted real-model benchmark.
Do not represent mocked responses as model-quality evidence. Keep offline checks in
CI and paid evaluation explicit. Fix critical failures before adding more tools.

Polish sources, proposal cards, empty/error/loading states, conversation reset and
context switching. Provide a visible indication of the selected workout/week and
whether a suggestion is merely advice, a pending proposal or already accepted.

For a hosted demo, isolate synthetic workspaces and enforce ownership of thread,
run, source-record and proposal IDs. Add access controls, rate/concurrency limits,
secret management and trace redaction. A local single-user v1 does not require a
public multi-tenant product. Personal records stay separate from the public demo.

Add a thin API if needed for deployment, without duplicating validation in routes.
Use durable checkpoints where resume is advertised; persisted run state does not
replace domain transaction/idempotency checks. Avoid distributed queues unless the
actual execution requirements justify them.

Publish reproducible setup, an architecture diagram, trace examples, evaluation
results and limitations, plus a short demo video. Measure cost and latency before
claiming improvements. Record corpus, prompt, model, policy and code versions.

Exit: all v1 capabilities and release gates below pass, and someone can try or watch
the complete experience without your personal data or an account connector.

## Evaluation and release gates

Maintain approximately 30–40 reviewed cases across retrieval, explanation, conversation,
substitution and weekly decisions, plus targeted backend failure regressions. Reserve
held-out cases and repeat a subset to observe model variability. This small benchmark
supports engineering claims, not clinical or population-level conclusions.

- Retrieval: relevant-passage recall/ranking against annotated sources, including
  paraphrases and questions with no suitable source. Compare keyword, embedding and
  hybrid variants under the same corpus; add reranking only after a measured benefit.
- Answers: factual consistency with the saved workout, supported citations, correct
  applicability limits, appropriate abstention and absence of invented rationale.
  Citation-ID existence alone is insufficient; inspect whether the passage supports
  the claim. LLM judges may assist but cannot be the only assessment.
- Agent behavior: tool/task success, clarification when information is missing,
  correct follow-up context, no unnecessary tool loops, and bounded failures.
- Planning choices: hard validity in code and preference alignment by a human rubric
  allowing multiple valid answers. Do not equate one spacing score with optimality.
- Persistence/security: zero failing release-critical tests for unauthorized access,
  stale proposals, completed-history changes, duplicate writes, malformed tool IDs,
  prompt injection in notes/documents and cross-workspace access. Test outage/retry
  and cancellation as well as the successful path.
- Operations: report sample counts, failures, latency distribution, tool/model calls
  and token cost. Compare the same fixtures/configuration and publish negative results.
- Set soft-quality acceptance targets after the baseline and before tuning. Critical
  failure tests must all pass; passing a small suite is not a universal guarantee.

Live-model evaluation and some human review are necessary before claiming quality.
The user's review should focus on actual explanations, alternatives and workflow,
not another long architecture questionnaire. Review new numerical adjustment policies
before activating them. Real account access or new hosted data sharing remains outside
this documentation task.

## Timeline, scope and next action

Estimate: approximately 14–17 focused working days, with a usable explainer around
stages 1–2 and an actionable assistant at stage 4. Some work can overlap, but evidence
quality and meaningful evaluation may extend the calendar. Do not promise the full
release in one week. Test/evaluate during every stage, not only at the end.

If time grows, defer richer technique content, free-text feedback extraction, advanced
reranking, API extraction and hosted live generation first. A recorded synthetic demo
can accompany local v1. Weekly option selection can be a subsequent release, but do
not label the complete planning-assistant scope finished before it is delivered.

After v1: optional activity imports, history-based performance analysis, richer actual
metrics, four-week alternative selection, evaluated longer-horizon adaptation, React
and external MCP access. None is a prerequisite for the bounded assistant. Insights
is retained; a new reporting engine, fine-tuning and multi-agent system are deferred.

The staged local implementation is now present. The next release work is a budgeted
live-model benchmark and human review, followed by any fixes those results justify.
Hosted authentication, public-demo isolation and background cancellation remain
deployment work; activity imports and learned adaptation remain later milestones.

## Why this is an AI engineering portfolio milestone

A small employer-posting sample reviewed on 2026-10-09 emphasizes model evaluation,
tool use, retrieval, orchestration, reliable services and observability. It is not a
representative market survey or a guarantee of hiring outcomes:

- [Gamma, AI Engineer](https://jobs.ashbyhq.com/gamma/6ed26f6b-bb17-41a5-8f63-f1901554cb6b):
  prompting/evaluation and ownership of quality, latency and cost.
- [Re:Build, Senior AI Engineer](https://job-boards.greenhouse.io/rebuildmanufacturing/jobs/4689755005):
  agent tooling, frameworks, retrieval, tracing and production reliability.
- [Schonfeld, AI Engineer Junior/Senior](https://job-boards.greenhouse.io/schonfeld/jobs/7843962):
  agents/RAG, evaluation/observability and reusable platform components.

The deliverable demonstrates these through an actual user task and measured results,
not through the number of frameworks installed. The deterministic planner remains a
valuable tool and baseline; research citations do not certify every existing workout.
