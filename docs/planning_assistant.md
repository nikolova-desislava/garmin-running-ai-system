# Workout explanation assistant

Updated: 2026-11-03. Scope: explanation-only, per the
[interview specification](../.plans/workout-explanation-evidence-spec.md).

## Supported experience

The shared Training/Plan panel explains the selected workout or week, including
unaccepted previews. First answers cover purpose, saved goals and place in the week.
Follow-ups explain documented muscle/movement roles, run segments and progression,
adding context beyond the displayed prescription. Suggested questions appear only
when the necessary descriptive content or recorded decisions are available.

Planning, manual editing, completion, optional actual quantities and feedback are
unchanged. React, reports, imports and adaptation remain deferred. The assistant
does not propose substitutions, dose changes or schedule changes and does not assess
symptoms or provide disease/treatment advice. Boundary requests get a brief response;
explicit medical/change requests can be answered without an API key or provider call.

## Authority and compatibility

Prompt `workout-explainer-v1` uses a narrow `ExplanationDecision` provider schema.
Legacy contracts remain readable for persisted history and tests, but unsupported
legacy routes are converted to scope boundaries before any action. The graph contains
load-context, route, clarification, retrieval and answer nodes only.

Assistant runs/messages may be written; training data may not. Pending-change controls
are absent from the panel. Old proposals are preserved and the legacy acceptance entry
point rejects calls without modifying them. Old conversation history is excluded from
new model context across the prompt-version boundary. Symptom facts are not carried to
new contexts, and the router cannot request symptom clarification slots.

Current state is re-read for accepted plans, selected workout targeting retains explicit
name/date overrides, and fingerprints reject stale submissions. No database transaction
spans a model call. Provider failures are recorded and leave training usable.

## Explanation coverage and recorded reasons

`explanation_content.py` reuses the exact 34-entry exercise catalogue, including muscle
roles, movement descriptions and existing source URLs. Separate authored run notes cover
all 23 `RUNNING_TEMPLATE_CATALOG` templates and their warm-up/work/recovery/cooldown roles.
They are attached to assistant views after planning, not used as selection rules.

`assistant_rationale.py` resolves saved intention links, never fuzzy date/name matches.
Current builders already save change reasons, decisions and composition traces. The
composer additionally records the actual filtering and ordering basis for new choices.
No historical trace is backfilled. Edited prescriptions retain a changed status.

For a direct why/selection question with an unavailable or changed trace, the service
returns a deterministic notice and documented facts rather than asking a model to
invent the reason. Other answers are instructed to distinguish descriptive roles from
recorded personalized selection reasons. Unknown custom exercises are explicit gaps.

## Why this plan?

`evidence_trail.py` creates a server-owned snapshot tied to the resolved subject and
source fingerprint. It is persisted in both run state and the assistant message.
The expandable panel shows:

- Saved prescriptions, goals and relevant recorded outcomes/feedback.
- Recorded decisions and application rules, with changed/unavailable status explicit.
- Cited claims with a short supporting passage, source title/link and limitations.
- Relevant uncertainty.

Passage identities and hashes preserve provenance. Model-supplied supporting excerpts
must be exact text from the supplied passage and at most 120 words. General research
does not prove an exact dose. Project evidence notes are labelled as authored summaries;
they must not masquerade as primary-source quotations. Missing/changed current sources
show a notice while retaining the frozen excerpt. Historical messages with links only
are labelled as lacking a frozen excerpt. Reference/excerpt validity does not prove
semantic entailment; human review is still needed.

## Verification and review

Run `python scripts/check_core.py` for synthetic planner/assistant/UI checks. New scope
tests cover forbidden model routes, explicit boundaries, disabled historical acceptance,
catalogue/template coverage, unknown/custom records, evidence snapshots and excerpts.
Existing context, targeting, preview, feedback and planning tests remain in the suite.

Create a model-free review packet with:

```bash
python scripts/review_workout_explanations.py --output-dir artifacts/explanation-review
```

The script uses a disposable synthetic SQLite workspace, fixed profile/cutoff and no
provider. It refuses an existing output directory. The five cases are strength, HYROX,
quality running, week/progression and an older workout with a missing reason. A saved
[draft packet](explanation_review/review.md) is ready for user review. Drafts show the
available content and provenance; they are not production AI answers or evidence of
model quality. Live verification requires a separately agreed budget.

Earlier October evaluation results describe the previous adjustment/symptom-capable
assistant. Preserve them as history, not validation of this narrowed scope. Publication,
privacy and independent review gates remain outstanding.
