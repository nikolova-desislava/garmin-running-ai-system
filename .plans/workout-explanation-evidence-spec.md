# Workout explanations and evidence trail

Status: implemented locally. Synthetic verification complete; user review and separately
budgeted live-model verification remain pending.
Date: 2026-11-03.

## Goal and scope

Refine RunSage into an explanation-focused assistant while preserving existing
deterministic planning and feedback. Help the athlete understand a selected workout,
its relationship to saved goals and the surrounding week, and the basis for its
design. This specification covers steps 1–3 of the agreed roadmap.

Confirmed non-goals: React migration, reports, activity upload/synchronization,
automatic adaptation, predictive ML, new workout policies, exercise substitutions,
session reductions, rescheduling through the assistant, symptom assessment, disease
guidance and treatment advice. Existing manual planning/editing and feedback remain.

## Confirmed user experience

- The first explanation is concise and covers purpose, important exercises or run
  segments, connection to saved goals, and place in the week where documented.
- Do not repeat the entire prescription or add generic caveat footers unrelated to
  the question. Use relevant detail rather than compulsory sections with empty content.
- Follow-ups can explain exercise roles, muscles trained, practical execution,
  weekly structure and progression when supporting content exists.
- Running follow-ups add context beyond displayed paces: recovery intervals,
  warm-up/work/cooldown structure, and the documented purpose of the session.
  Do not generate a new pace or dose.
- Suggested questions are contextual and backed by available content. Do not offer
  a shortcut whose expected answer is merely that the system has no information.
- Retain conversational follow-ups and authoritative workout/week selection.
  Changing selection must not cause an explanation of the previous workout.
- Both preview and accepted-plan explanations remain supported.

## Recorded reasons versus descriptive facts

Only explain why a specific choice was made when that reason is recorded and linked
to the relevant planning decision. Never reconstruct selection intent from a generic
exercise description, source passage, name/date similarity, or fluent model inference.

Documented descriptive facts remain available independently: what an exercise trains,
its movement role, or what a run segment means. Older workouts without a decision
trace can show these facts while marking the original selection reason unavailable.
Do not invent or backfill historical reasons. For edited prescriptions, original
reasons must not be presented as reasons for the edited content unless explicitly linked.

For new generation, record the actual decisions taken by existing builders, including
any currently missing selection reasons, without changing their choices or doses.
If a reason was not captured, preserve that absence explicitly.

## Content readiness

Audit all exercises and running types currently reachable through the active planner.
Create a coverage inventory rather than assuming every catalogue entry is used or
every generated workout has the same explanation requirements.

Complete documented purpose, muscle/training roles and relevant execution notes for
the supported generated content. Reuse the exercise catalogue, running templates,
existing reviewed evidence and saved intention/decision metadata. Newly added claims
need an inspectable source or explicit application-policy basis. Preparation must
not silently alter composition metadata that affects selection or progression.

For normal generated workouts, supported explanation questions must have substantive
content. Unknown custom exercises and older incomplete records remain explicit exceptions;
do not guarantee answers to arbitrary questions or compensate by fabricating content.

## Evidence trail

Each answer has a concise main explanation and an expandable **Why this plan?** panel.
The panel presents only relevant available information, distinguishing:

1. Saved facts: prescription, selected goals, commitments and relevant dated feedback.
2. Recorded planning decisions and application rules/calculations.
3. Research support for specific general claims.
4. Relevant uncertainty, missing reasons and applicability limits.

For each research reference show the supported claim, a short supporting passage,
source title/link and a relevant limitation. Authored evidence notes and summaries
must be labelled honestly; do not display a summary as a verbatim primary-source quote.
Linking a study about a general principle must not imply proof of the exact exercise
combination, dose, pace or progression. Application rules appear separately.

Retain source/passage identities and hashes behind readable labels. Validate reference
resolution in code; semantic support requires review beyond checking an ID or keyword.
When a saved source is unavailable, show that state instead of substituting a new source
and implying it was the original evidence.

## Read-only assistant boundary

New assistant turns may explain, retrieve and persist conversation/run metadata, but
must not create actionable adjustment proposals or modify training records. Remove
adjustment shortcuts and approval controls from the active assistant experience.
Requests to replace an exercise, move a run or change a dose receive a brief scope
boundary and a pointer to an existing manual control only when that control actually
supports the request. Never imply an action was applied.

Pain/disease questions receive a brief scope boundary without collecting symptom
assessment facts or generating treatment/workout-modification advice. Do not continue
the previous symptom-assessment workflow.

Existing accepted plans, outcomes, feedback, audit records and conversations are
preserved. Historical proposal handling must not accidentally re-enable assistant
mutations; resolve presentation non-destructively during implementation.

## Implementation approach

Use existing Python/Streamlit surfaces for this pass; React is a later milestone.
Reuse typed assistant context, catalogue content, recorded rationale, planning claims,
retrieval and model contracts instead of adding parallel sources of truth.

Relevant current modules:

- `garmin_training/planning_assistant.py`: routing and orchestration.
- `garmin_training/assistant_model.py`, `assistant_contracts.py`: model boundary.
- `garmin_training/assistant_context.py`, `assistant_rationale.py`: facts and lineage.
- `garmin_training/planning_claims.py`, `evidence_rag.py`: claim basis and passages.
- `garmin_training/ui/assistant.py`: answer, questions and expandable evidence display.
- `knowledge/workout_library/`: exercise and running explanation content.

Keep model calls outside database transactions. Preserve current-context/fingerprint
checks and planned-versus-actual distinctions. Feedback can inform an explanation;
it cannot trigger automatic adaptation. No broad infrastructure rewrite is needed.

## Failure states

- Model unavailable or malformed response: clear retryable error; training remains usable.
- Missing decision reason: descriptive explanation remains available; selection reason
  explicitly unavailable.
- Missing supporting evidence: no invented source or evidence-backed claim.
- Unknown/custom exercise: identify the coverage gap without fuzzy identity matching.
- Changed selected context: refresh/re-read or reject stale submission rather than answer
  for the wrong workout.
- Out-of-scope change/medical request: short boundary, no proposal or assessment flow.

## Verification and acceptance

Automated checks must establish:

- Coverage for all active generated exercise and run types, including relevant reasons
  and content-backed suggested questions.
- Unchanged workout choices, quantities, scheduling and feedback behavior on representative
  fixed inputs after adding explanation metadata/content.
- Assistant requests cannot create/accept changes, including explicit or injected requests.
- Correct distinction between facts, descriptive content, recorded rationale, policy and
  research; older/edited records never acquire invented selection reasons.
- Source references resolve and evidence panels display claim, passage, title/link and
  limitations with honest source labels.
- Correct workout targeting, follow-ups, previews and context changes.
- Clean out-of-scope, missing-source and model-failure behavior.

Prepare representative explanations for the user's review: strength, HYROX, a quality
run, week/progression, and an older workout missing a reason. Review usefulness,
accuracy, concision and evidence support; retain failures and corrections. Mocked
answers verify software behavior, not live model quality.

Live provider calls require a separately agreed budget; this interview authorizes
no paid evaluation batch. Independent expert/clinical validation is not established
by the user's review or automated checks.

## Delivery sequence

1. Inventory content/rationale coverage and assistant mutation entry points.
2. Complete explanatory content and capture genuine new-generation reasons, preserving
   planning output and history.
3. Narrow assistant routing/contracts/UI to explanations and scope boundaries.
4. Add the expandable evidence trail using existing provenance.
5. Run focused correctness/workflow checks and prepare the representative review packet.
6. Conduct user review and, with a separately agreed budget, live model verification.

## Assumptions and open details

- No fixed word count is required; concise first answers and focused follow-ups are
  confirmed, with concrete copy refined through examples.
- Exact evidence-panel layout and content schema are implementation choices within
  the confirmed display requirements.
- Prefer no destructive schema/data cleanup; legacy proposal tables/code may remain
  inactive where removal would add risk. The active assistant must remain read-only.
- Any future expansion into reports, React or adaptation requires its own scoped work.

## Implementation verification — 2026-11-03

- 1,035 tests passed in the broader non-historical-data suite on Python 3.12.
  Five historical processed-data, feature, classification, model-artifact and report-
  artifact test modules were excluded because they require private/generated files.
- A 32-case comparison against the prior committed composer matched every output
  except added selection-reason metadata.
- Offline evaluation completed for 30 retrieval scenarios and 15 updated explanation-
  scope review cases. This does not score live answer quality.
- Five synthetic, model-free draft examples and their frozen evidence snapshots are
  saved in `docs/explanation_review/`. Human review remains pending.
- No paid calls, application-database writes, migrations, publication or deployment.
