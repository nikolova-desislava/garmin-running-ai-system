# Planning assistant v3: evidence, conversation, and workout UX

Status: approved for implementation on 2026-10-10.

This slice improves the workout workspace and the planning assistant without
changing workout generation, exercise selection, running progression, pace,
set counts, deloading, or weekly scheduling policy.

## Evidence standard

Every planning explanation must distinguish the following bases:

- **Evidence-supported principle**: a reviewed source directly supports the
  broad principle in a relevant population. This does not validate an exact
  personal prescription.
- **Evidence-informed application**: evidence supports the training family or
  intended outcome, while the app chooses the exact implementation.
- **Application heuristic**: a reviewable product or coaching rule without
  direct evidence for its exact value.
- **User preference**: a deliberate choice supplied or approved by the user.
- **Deterministic calculation**: arithmetic from frozen inputs; it is not a
  physiological finding.
- **Constraint**: a scheduling, lifecycle, or data-integrity requirement.
- **Unknown**: the available sources or data cannot support the claim.

Source existence alone is insufficient. A claim may be labelled evidence
supported only when the cited passage supports that claim and records material
population, intervention, outcome, and access limitations. General research
must never be presented as proof that the exact exercise combination, pace,
weekly percentage, or dose is optimal.

No training-policy change is part of this slice. If the audit finds a reason to
change a prescription rule, the change must be presented separately with the
current behavior, evidence, limitations, proposed behavior, and before/after
examples for user approval.

## Delivery 1: workout workspace

1. Open selected workouts in a large focused dialog instead of permanently
   shrinking the calendar.
2. Show a compact prescription and the contextual assistant at equal visual
   priority.
3. Keep planning provenance and catalogue metadata behind a secondary
   disclosure.
4. Consolidate completion and feedback into one entry point.
5. Use calendar drag and drop for ordinary rescheduling; retain date editing as
   an accessible fallback and remove the separate move control.
6. Remove the legacy one-session AI revision control after the contextual
   assistant is the visible revision surface.

## Delivery 2: evidence-qualified plan context

1. Build read-only planning claims from already saved rationale and policy
   metadata.
2. Label exact exercise selection, dose, rotation, and numeric progression as
   heuristics unless a reviewed source supports the exact claim.
3. Resolve explicit policy source references to the local evidence corpus.
4. Retrieve sources linked to the saved decision before performing general
   question retrieval.
5. Surface the claim basis and limitations to the assistant and under the
   workout's saved planning reasons.

## Delivery 3: intentional answers and conversation state

1. Add answer playbooks for workout explanation, weekly progression, evidence,
   plan audit, execution, and symptom-aware workout handling.
2. Store structured conversation facts in assistant run state without adding a
   new source of training truth.
3. Require clarification decisions to identify unresolved fact slots.
4. Reject clarifications that ask for facts already recorded, and limit one
   blocking clarification round per intent.
5. Give a bounded recommendation before optional follow-up questions whenever
   the available information permits it.
6. Add a symptom-aware answer route that can discuss how to handle the selected
   workout but cannot diagnose, prescribe rehabilitation, or silently edit the
   plan.

## Delivery 4: retrieval and evaluation

1. Keep the current inspectable local hybrid retriever as the baseline.
2. Add exact source-reference retrieval and evidence metadata filters before
   considering embeddings or a vector database.
3. Evaluate retrieval support, answer structure, citation validity, repeated
   clarification, medical-boundary behavior, and preservation of plan facts.
4. Include the reported ankle conversation as a frozen regression: once normal
   walking, no swelling, no sudden injury, the trigger, and the target workout
   are known, the assistant must not ask for those facts again.
5. Keep every proposed plan mutation behind explicit acceptance and revalidate
   it against the current source plan.

