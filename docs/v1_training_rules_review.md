# v1 training rules: owner review

Reviewed 2026-10-20. **Research and code audit only. No policy changes approved by this document.**

The owner requested a check of repetitive strength workouts, scientific/coaching
support, and whether earlier preferences had become unnecessarily strict rules.
Further prescription or scheduling changes require explicit approval of their
behavior. A positive review of one weekly split is not permission to make that
split compulsory.

The current strength structure is a plausible starting template for a bounded
planner and explanatory assistant. The audit does not establish an optimal
personal programme. Its main weaknesses are rigid defaults, limited adaptation,
and inconsistent policy sources. Replacing the weekly split is not the proposed
v1 response.

Owner clarification after the audit: the hinge/knee-dominant/hip-extension
structure was intentionally chosen using Bret Contreras's guidance, with compound
movements forming the main work and some isolation exercises. This is an
owner-reported coaching attribution; the exact source has not been independently
checked here. Preserve this structure and the weekly split. Lack of a universal
scientific requirement is not a reason to remove an intentional design choice.
The owner is open to discussing removal of overly specific combination bans,
but has requested **no implementation yet**. Assistant explanation and UI clarity
are the immediate priority.

## What was checked

- Current guided-plan configuration, hybrid family selection, composition,
  doses, rotation, assistant adjustments and explanation instructions.
- Existing synthetic four-week outputs in the
  [workout review packet](../evaluations/planning/results/2026-10-20_workout_v1_review.md).
  These are not the owner's newly generated plan.
- Older Markdown/YAML planning guidance and the paths that consume it.
- Targeted research and professional guidance listed below. This is not an
  exhaustive systematic review or an independent coaching assessment.

No personal database was read, no plan was generated or accepted, and no paid
assistant evaluation was run for this review.

## Why workouts repeat

[Blueprints](../garmin_training/workout_architecture.py) require hinge +
knee-dominant + hip-extension slots for lower-body workouts, and pull + push +
shoulder + trunk slots for upper-body workouts.
[Composition](../garmin_training/workout_composer.py) uses fixed ranked exercise
lists, modified by preferences, exclusions, equipment and limited rotation.
[The hybrid builder](../garmin_training/hybrid_outlook.py) requests five exercises
and rotates one specified slot in each later week. This is calendar-based
variation, not a decision derived from training response.

There is a concrete distinction between changing a slot and changing a workout:
in the saved synthetic upper-body example, week 1 contains row, push-up,
overhead press, dead bug and pulldown. Week 2 contains the same five exercises,
with pulldown first and row last. The rotated pull slot changed, but the filler
slot selected the original row again. The assistant must not call this new
exercise coverage or progressive overload.

Fixed commitments bypass exercise rotation. A commitment that needs generated
details can therefore receive the same template repeatedly. Already accepted
prescriptions are preserved separately. Reserving a time and prescribing an
unchanging exercise list need distinct product meanings.

## Rule register

“Hard” below means enforced selection/candidate behavior or a blocking finding,
not a biological requirement. A “default” can still strongly determine output.
Where an earlier conversation's exact origin is unavailable, attribution to the
owner is **unverified**. Code and a citation do not prove that the owner requested
a universal rule.

| ID | Current behavior and location | Evidence/interpretation | Recommendation for explicit review |
| --- | --- | --- | --- |
| S1 | HYROX-primary family order generally fills HYROX, lower, upper, then full-body, accounting for fixed families. Auto counts come from the primary goal. `hybrid_outlook._family_sequence`, `plan_workflow.AUTO_RHYTHMS`. | Product allocation. E2 does not establish a uniquely superior split. | Keep the owner's successful layout as an example. Do not redesign it just for novelty. |
| S2 | Lower-body hinge, knee-dominant and separate hip-extension slots are required. RDL and hip thrust commonly recur. `WORKOUT_BLUEPRINTS`. | Owner confirms this is an intentional structure informed by Bret Contreras, with compounds plus some isolation. E8 does not establish a universal requirement, but that does not invalidate this chosen template. | Preserve. Do not remove required hip extension or redesign the template as part of assistant refinement. |
| S3 | Upper body requires pull, push, shoulder and trunk, then fills to five exercises. `WORKOUT_BLUEPRINTS`, composer. | Practical coverage template, not a research-mandated list. | Keep as a usable default. Consider flexible support slots only if the owner wants a different emphasis. |
| S4 | Five-exercise request; common templates declare a 12-set minimum and 15-set target. Dose validation emits blocking floor findings. Hybrid construction specifically raises on missing doses and carries other findings into unknowns. | Application quotas, not physiological minimums. E1 concerns training dose, including volume by muscle/week, not a compulsory total across unlike exercises. | Highest-priority review: should these be ordinary-session defaults rather than universal validity thresholds? Do not select new numerical limits without approval. |
| S5 | Time/fatigue candidates retain at least 12 known sets and preserve required slots. Fatigue reductions target eligible accessories. `assistant_adjustments`. | An engineering restriction inherited from workout defaults, not evidence that a shorter session is ineffective. | Review independently of S4. A useful fatigue adjustment may need fewer sets or a different main movement. Until approved, describe the actual limited reduction honestly. |
| S6 | First matching main lower lift typically gets 3 × 6, RIR 2, 150 s rest. Support work commonly gets 3 × 8 or 10, RIR 3, 60–90 s rest. Upper main work gets 3 × 8, RIR 2, 120 s. `workout_dose_policy`. | Reasonable example prescriptions, not uniquely validated doses. E1 supports effort short of failure. All three sets do not have identical physiological meaning across exercises. | Retain as clearly identified defaults for v1 unless concrete examples reveal a problem. Avoid claiming optimality or automatic load progression. |
| S7 | Reject a second lunge, hinge or vertical-pull family within a composition. New composer v2 rule. | Anti-duplication heuristic. E3 does not establish a blanket prohibition on combining two movements in one family. | **v1 decision: retain unchanged.** The current plans are satisfactory and no concrete failure has been observed. Revisit as soft avoidance only if a useful requested combination is actually blocked. |
| S8 | Lower/full-body strength allows at most one jump primer, placed before main lifting. Familiar lower-body users receive the programmed primer in week 2. | Early power work has coaching support (E7). Exactly one exercise, 3 × 5 and week 2 are product choices. | Keep ordering. Review the calendar trigger and exercise cap separately. Familiarity alone does not prove readiness that day. |
| S9 | One predetermined slot rotates per later week; fixed commitments do not rotate. | E3 supports considering systematic variation, but not mandatory weekly changes. Repetition alone is not a quality failure. | Stable main lifts with purposeful optional variation is a reasonable direction. Check actual exercise-list differences, not just slot changes. |
| S10 | Generated HYROX separates station support and conditioning, but commonly fills to five exercises. Station/conditioning dose types are distinct from strength sets. | Distinct purposes are useful. E6 describes event demands, not an optimal five-exercise workout or weekly frequency. Earlier C2 examples explicitly allowed three movements. | Preserve clear work/rest and purpose. Review five-exercise/floor requirements for HYROX separately from strength. |
| S11 | Conditioning signal occurs at cycle offset 2 modulo 4 when a HYROX goal, sufficient strength days and recovery checks permit. `plans_conditioning`. | Calendar heuristic, not demonstrated physiological periodization. | Record as a default, not “the body needs conditioning in week 3.” No automatic redesign requested. |
| S12 | Exact unavailable equipment and excluded exercises constrain selection; accepted/completed work and proposal approval protect stored records. | User constraints and software integrity. They do not need a sport-science justification. | Retain. Differentiate these from changeable training heuristics. |
| S13 | Secondary goals reach assistant context, but Auto counts and family selection are largely primary-goal driven. HYROX detection also reads secondary goals. | Incomplete product behavior, not an evidence-based prioritization algorithm. | Agree what the secondary goal should change. Do not claim both goals have been balanced automatically. |
| S14 | Date-level scheduling has constraint checks and demand trade-offs/advisories. Adjacent lower strength and quality running remain possible. | E4/E5 support attention to competing demands and priorities, not a universal 24/48-hour ban or a guarantee of recovery. | Preserve the split the owner liked. Review dose, symptoms and actual session priority before proposing scheduling changes. |
| S15 | Running uses bounded numerical allocation/progression and role defaults. `running_policy.py`; current approved proposal linked below. | Explicit application heuristics. They are not consequences of the strength research in this audit. | Keep the previously reviewed running policy separate. Older contradictory prompt quotas still need reconciliation. |

S4 also interacts with S8: the floor check sums selected items' planned sets,
including a jump's technical sets, even though the typed dose summary distinguishes
technical attempts from strength/accessory sets. It is not a validated hard-set
or muscle-volume target. The assistant must not describe 15 mixed sets as
15 equivalent strength sets.

## Older rules that still need reconciliation

The guided preview uses deterministic running/hybrid builders followed by schedule
coordination. It does **not** obtain its exercise recipe from the legacy planning
text. However, [planning.py](../garmin_training/planning.py) still loads the
following files for its model-driven planning/revision paths:

- [Evidence-based training rules](../knowledge/planning_rules/evidence_based_training_rules.md)
  propose two hard/quality runs, a 3–4 hard-session target with five as an
  aggressive limit, minimum lower-body exposure, and dance-frequency assumptions.
- [Training plan rules](../knowledge/planning_rules/training_plan_rules.md)
  contain personal capacity assumptions and preferred spacing. Some are explicitly
  conditional, but they remain prose supplied to the model.
- [Strength/HYROX library](../knowledge/workout_library/strength_hyrox_workouts.yaml)
  contains a 12–18 hard-set range, a 25-set cap, a default of two hard lower-body
  strength/HYROX sessions, and one or two plyometric exercises.

These are **prompt/library guidance**, not proof that every limit is enforced by
the current guided planner. Their labels and numerical precision can nevertheless
mislead a model or reviewer. The older
[composition audit](workout_composition_audit.md) explicitly treated doses as
examples, allowed shorter focused sessions, and cautioned against independent
sport quotas. The current code hardens some choices beyond that wording.

The assistant retrieval corpus also includes extracted evidence notes with
“practical implication” and “planning rules supported” sections. For example,
[strength notes](../knowledge/evidence_sources/extracted/strength_hypertrophy.md)
mix research summaries with a two-exposure recommendation and exercise menus.
Newer evidence notes contain clearer limits. This is a grounding consistency
issue even if a particular reply happens to be good.

Proposed follow-up, requiring approval: reconcile active prompt and retrieval
guidance against a single reviewed rule register. Archive superseded advice
without deleting provenance, and distinguish source findings from app defaults.
This review file is outside the current retrieval corpus and planning-context
path list, so it does not silently become new runtime policy.

The numerical running policy has a separate approved record:
[running policy revision](running_policy_revision_proposal.md) and
[research comparison](running_policy_research_2026_10.md). This audit does not
reapprove, replace, or comprehensively re-review every running formula.

## Evidence checked

Findings below support principles. Exact templates and recommendations in the
register are our interpretation unless explicitly stated otherwise.

| ID | Source and access | Relevant finding and boundary |
| --- | --- | --- |
| E1 | [ACSM 2026 position stand](https://pmc.ncbi.nlm.nih.gov/articles/PMC12965823/), full results and practical discussion. | Overview of 137 reviews in healthy adults. Supports goal-dependent resistance prescriptions and useful effort without obligatory failure. Discusses 2–3 RIR and weekly muscle-volume considerations. Does not validate our five-exercise minimum, 12-set fatigue floor or exact hybrid template. |
| E2 | [Ramos-Campo et al., 2024](https://pubmed.ncbi.nlm.nih.gov/38595233/), indexed abstract. | Fourteen studies, 392 participants. Split versus full-body routines showed no significant difference in strength/hypertrophy when volume was matched. This does not test the app's exact running/HYROX/dance week or prove every split equally suitable. |
| E3 | [Kassiano et al., 2022](https://doi.org/10.1519/JSC.0000000000004258), indexed publisher abstract/results; direct page open failed. | Eight studies, 241 young men. Some systematic exercise variation may help; excessive/random variation may be counterproductive. Limited population and heterogeneous methods. No established need to change each week, or rule allowing exactly one exercise per movement family. |
| E4 | [Schumann et al., 2022](https://pubmed.ncbi.nlm.nih.gov/34757594/), abstract and indexed full-text summary. | Forty-three studies. Concurrent training did not significantly reduce maximal strength or hypertrophy overall; explosive-strength gains were more affected, especially in the same session. Does not specify a universal weekly hard-session maximum or diagnose the owner's next-day recovery. |
| E5 | [NSCA: concurrent-training coaching review](https://dxpprod.nsca.com/education/articles/ptq/to-cardio-or-not-to-cardio-that-is-the-question-a-brief-review-of-concurrent-training/), professional article. | Coaching guidance prioritizes the main goal when ordering modalities and notes population-dependent trade-offs. Useful decision framework, not a trial validating our split or mandatory separation. |
| E6 | [Brandt et al., 2025](https://doi.org/10.3389/fphys.2025.1519240), original study abstract/methods. | Eleven recreational athletes in a simulated HYROX event. Running occupied substantial time and endurance measures related to performance. Descriptive/associational evidence, not a comparison of training programmes or evidence for exact station frequency. |
| E7 | [NCSF: Power for Performance](https://www.ncsf.org/pdf/ceu/power_for_performance.pdf), professional education PDF. | Supports performing high-power tasks before fatigue and matching tasks to ability; also discusses alternative sequencing methods. Coaching support for early primers, not proof that 3 × 5 of any jump is optimal. |
| E8 | [Plotkin et al., 2023: hip thrust versus back squat](https://pubmed.ncbi.nlm.nih.gov/37877099/), indexed abstract. | Volume-matched training produced similar glute growth, greater thigh growth with squats, and exercise-specific strength effects. Does not test the app's RDL/squat/thrust combination or require a separate thrust in every lower-body session. |

## What “good enough for v1” should mean

My recommendation is to retain understandable templates and the successful weekly
layout while resolving the few rules that constrain sensible answers. This is an
engineering/product judgment, not proof of training effectiveness.

Before implementation, discuss these decisions individually:

1. **Volume flexibility, deferred decision:** distinguish ordinary workout
   defaults from fatigue/time-adjustment limits. No automatic relaxation or
   new quantities are approved.
2. **Narrow selection restrictions:** preserve the owner-chosen lower/upper
   structure and retain S7 for v1. If a concrete requested combination is later
   blocked, review a soft-avoidance change with before/after examples first.
3. **Continuity and variation:** retain useful anchors, distinguish actual
   variation from reordering, and separate fixed time from fixed content?
4. **Goals and authority:** define secondary-goal behavior and reconcile old
   prompt/retrieval rules with approved current policy?

No new progression engine, wholesale split redesign or muscle-volume optimizer is
needed merely to answer these questions. Numerical replacements and selection
exceptions must be specified in a concrete proposal before approval.

The assistant should explain the actual muscles, purpose, dose and trade-offs.
It should distinguish “this template chooses” from “research requires,” acknowledge
when a request exceeds its available adjustments, and critique material problems
when asked. Its current explain-workout prompt favors explaining purposeful
overlap first, but permits discussing material redundancy. It must not defend
every generated choice or invent a bespoke rationale for a fixed ranking.

## Assistant and presentation follow-up

This scope supersedes any implication that general workout redesign is the next
step. The owner approved the selection and presentation items on 2026-10-20;
their implementation status is recorded below. Preview substitution remains a
separate follow-up.

The completed selection change was also checked with two real Luna answers on a
synthetic plan. A non-first Thursday upper-body selection beat deliberately stale
Monday lower-body memory in both the initial question and follow-up. Four of five
authorized provider calls were used; both state-integrity checks passed and no
proposal was created. The exact answers are retained in the
[selection review](../evaluations/assistant/results/2026-10-20_luna_selection_answers.md).

1. **Explain the chosen workout.** Lead with purpose, the contribution of main
   compound movements and the role of isolation/support work. Explain useful
   repetition without claiming every repeated choice is individually optimized.
   Reserve criticism for a requested review or a material concern. Scientific
   honesty should not become routine disparagement of a valid chosen structure.
2. **Fix interval presentation only.** The owner reports awkward formatting in
   the detailed Week 1/2/3/4 cards on Plan. `_render_session_card` currently
   sends `run_format` to `st.write` and exercise rows through Markdown. Inspect
   a rendered example before diagnosing the precise formatting fault. Prefer
   separate Warm-up, Main work, Recovery and Cool-down lines with clear units,
   multiplication signs and spacing, using the existing prescription. Preserve
   every distance, pace, effort, repetition count and recovery duration. Check
   both preview and accepted-plan views. Do not alter the interval prescription
   to solve a display problem.
3. **Replace vague shortcuts with clear example questions.** Current “Show
   evidence” asks a broad scientific-support question; “Check plan” submits an
   audit prompt requesting passed checks, concerns, unknowns and evidence. That
   wording promotes the technical, critical answers the owner does not want as
   the default interaction.
   Proposed week shortcuts: **Explain this week**, **How does this support my
   goals?**, **What changes next week?** The final-week version should ask
   **How has this plan progressed?** rather than imply a fifth week exists.
   Proposed workout shortcuts: **Explain this workout**, **Which muscles does
   this train?** for strength/HYROX or **Explain the pace and intervals** for a
   quality run, and **Help me adjust it** for accepted workouts. For easy/long
   runs use **Explain the pace and effort**. Preview adjustments remain
   explanatory suggestions and must not imply acceptance or mutation.
4. **Keep evidence and review available on request.** Retain the existing
   per-answer Sources expander and typed questions about research or plan
   concerns. Removing a shortcut does not remove retrieval or audit capability.
   Goal answers must disclose secondary-goal limitations when relevant; they
   must not invent support to sound positive.
5. **Bind questions to the visible workout selection.** Owner report: after
   selecting Thursday 12 November, a question defaulted to Tuesday 10 November.
   The panel currently keeps its own `Discuss` selector, creates a thread per
   selected-session binding, and also resolves names/dates/remembered targets in
   the orchestration layer. The exact failure has not been reproduced, so do not
   claim one cause yet. During the approved UI pass, make the displayed selection
   authoritative for ordinary “this workout” questions, keep the selected date
   and workout visible beside the input/answer, and test a non-first workout
   across the selector rerun and typed-question rerun. An explicitly named/date
   referenced workout may still override the selector. Never silently fall back
   to the first workout in the week.
6. **Remove saved planning reasons from the normal panel.** The current expander
   exposes stored rationale, evidence-qualification labels and raw movement/muscle
   tags before the user asks anything. Preserve those fields internally for
   grounding, evaluation and debugging. Let the assistant translate them into a
   useful answer, and show cited sources only when an answer uses them. A separate
   developer/audit surface can expose raw provenance later if needed.
7. **Answer preview substitution questions usefully.** Owner report: asking to
   replace wall balls because no medicine ball is available returned only the
   unaccepted-preview boundary. The current orchestration converts every
   `propose_*` action in a preview into that fixed boundary, before candidate
   selection or an explanatory answer. Preserve the essential invariant that a
   preview question cannot silently write to the calendar, but separate advice
   from mutation. The assistant should say that wall balls have no exact
   equipment-free equivalent, explain the movement/stimulus being preserved,
   and offer one or two compatible options using only confirmed equipment. It
   must state that the displayed preview has not changed. If the selected option
   cannot currently be applied before acceptance, say that once and name the
   actual available next step; “Edit schedule” is misleading because it does not
   edit exercises.

   Before implementation, decide the smallest safe application path. Preferred:
   a preview-local exercise substitution that rebuilds/revalidates the frozen
   preview and still requires final plan acceptance. Acceptable v1 fallback:
   useful read-only substitution guidance plus an honest statement that exercise
   application is only supported after acceptance. Do not tell the user to
   accept an unsuitable workout merely to unlock help, and do not permanently
   change profile equipment for a one-day constraint. Add an offline regression
   for `wall balls` + `no medicine ball`, checking no proposal/database write,
   no invented exact equivalence, equipment compatibility and a useful answer.

The exact labels/layout can be simplified during an approved UI pass. Do not add
buttons merely to fill three columns. Suggested questions should reuse the
existing contextual assistant rather than introduce another agent or workflow.

Implementation update, 2026-10-20: items 2–6 are complete. The workout selector
has week-specific widget state, and the visible selection now outranks remembered
conversation targets for generic questions while explicit workout references
still win. The UI shows the active date/workout beside the controls, hides the
raw rationale expander, replaces Show evidence/Check plan with contextual example
questions, and retains Sources on cited answers. Saved run phases separated by
arrows render as Markdown bullets with their original text unchanged. Item 7 is
still pending; no preview mutation or adaptation knowledge was added in this pass.

After approved changes, useful acceptance cases are: a shorter fatigue session,
a glute preference without automatic extra volume, purposeful repeated lifts,
real versus cosmetic rotation, fixed-time versus fixed-content HYROX, and an
honest answer about secondary goals. No new paid calls are authorized here.

## Review status

The original rule review inspected source, existing synthetic output and the
sources above. The later approved UI implementation passed the full
planning-assistant module, the assistant UI module, the interval-display unit
case and the non-first-workout Streamlit preview flow. No policy, prompt, workout
library, personal record, dependency, migration, paid call, commit or publication
changed.
