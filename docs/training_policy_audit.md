# Training policies — review draft, batch 1

Date: 2026-09-30. **Direction reviewed positively; not implemented or committed.**

The next review is [Workout composition — batch 2](workout_composition_audit.md).
It adds concrete running/HYROX examples and running/dance support work. Approval
of the direction does not approve every numerical example or activate policies.

This document proposes wording for running progression and combined workload.
It also identifies the next HYROX/gym/dance research tasks. It is outside the
planner's explicit context paths: writing it does not change generated workouts.
Existing runtime rules and workout libraries remain untouched pending review.

## Start here: the decisions to review

| ID | Proposed direction | Basis | Proposed disposition of current guidance |
| --- | --- | --- | --- |
| R1 | With three runs, prefer easy + easy long + one quality session when appropriate | User preference + scheduling heuristic | Revise the two-quality-like-run default |
| R2 | With two runs, select roles from block priority and other training, not one universal pair | Heuristic; direct evidence gap | Revise unconditional quality + easy default |
| R3 | Repeat a purposeful quality-session family; progress from actual response | Heuristic informed by training principles | Make currently loose progression explicit |
| R4 | Inspect weekly volume and individual run distance separately; no universal safe percentage | Research-informed caution | Remove scientific authority from the weekly 10% rule |
| R5 | Review fatigue and block progress; deload when justified, not automatically every fourth week | Consensus + heuristic | Clarify examples that imply a fixed build/deload cycle |
| R6 | Treat race tapering separately from a recovery week | Endurance evidence, event-specific limits | Add an explicit distinction |
| L1 | Allocate combined training demand, not independent sport quotas or a universal workout maximum | Evidence-informed heuristic | Revise the 3–4/5 hard-session ceilings |
| L2 | Evaluate spacing across week boundaries; date-only plans cannot guarantee hourly recovery | Engineering + heuristic | Retain advisory spacing, make its limits explicit |
| L3 | Count embedded HYROX running in load without silently changing weekly target semantics | Engineering + event demands | Separate physiological exposure from calendar counts |
| L4 | Adapt after missed work without rewriting history or creating catch-up debt | Product invariant + heuristic | Extend existing history-preserving lifecycle |

The user has accepted the general direction; detailed defaults remain proposals.
Labels are deliberately separate: **evidence** means
a reported result; **heuristic** means our proposed practical interpretation;
**preference** means a desired product behaviour; **invariant** means data/constraint
correctness. None of these establishes an individually safe prescription.

The [source notes](training_policy_evidence.md) record populations, findings,
access limitations, and unsupported inferences for 13 checked publications.

## What the current implementation actually does

- [planning.py](../garmin_training/planning.py) loads two rule documents, workout
  libraries, and evidence indexes into the prompt. Individual extracted research
  notes are not all loaded by that explicit context list. Requesting citations
  does not establish that the generated explanation follows a study.
- [Evidence-based rules](../knowledge/planning_rules/evidence_based_training_rules.md)
  default to a quality run, a HYROX-compromised/tempo run, and an easy run. The
  [running evidence notes](../knowledge/evidence_sources/extracted/running_training.md)
  instead suggest starting with one key running workout. The same rules also mix
  a general 3–4 hard-session target with a possible five-session aggressive week.
- [Training rules](../knowledge/planning_rules/training_plan_rules.md) acknowledge
  that the weekly 10% reference needs verification but also suggest historical
  running volume might justify faster increases. Older capacity is not evidence
  of current tolerance after a break.
- [Running templates](../knowledge/workout_library/running_workouts.yaml) contain
  progression suggestions and a two/three-build-weeks example, not a stateful
  progression controller. Their HYROX-first framing also needs review against
  current structured priorities.
- [Scheduling policy](../garmin_training/scheduling_policy.py) enforces generated
  same-day capacity/category rules and supplies fatigue advisories. Two sessions
  per date is a product limit, not physiological clearance.
- [Feedback context](../garmin_training/training_feedback.py) defaults to 14 days
  and preserves factual outcomes. That is not a complete, deduplicated 30-day
  distance history or a measurement of all gym/dance load.

## Proposed wording: running

### R1 — Three-run structure

> When three runs are requested, use one easy run, one predominantly easy longer
> run, and one goal-specific quality run as the preferred starting structure.
> Apply it only when recent training and the rest of the week support it. Shorten
> or replace the quality/longer exposure when recovery or history warrants it;
> explain the change rather than silently abandoning the preference.

This is the user's preference plus a **proposed heuristic**, not a combination
proven optimal by E01/E02. A long run is relative to recent capability, not a
mandatory distance or necessarily a hard cardiovascular session. Track its
duration/leg demand separately. Do not impose an 80/20 ratio by counting sessions.
Threshold work can be continuous or interval-based; “tempo versus intervals”
should not confuse delivery format with training purpose.

**Review/test:** three runs plus a hard HYROX session must not automatically yield
two additional hard runs. A beginner/returning runner must not receive a long run
solely to fill the role. Exact requested dates/details remain fixed.

### R2 — Two-run decision table

These are **candidate defaults**, not research-established rankings. E01/E02 do
not settle this question. Choose using actual history, current priorities, event
distance, remaining weeks, recovery, and embedded running from HYROX.

| Situation | Candidate allocation | What is deliberately not maximized |
| --- | --- | --- |
| Building consistency, returning after interruption, or reduced recovery | Two easy runs; one may be modestly longer if already tolerated | Dedicated hard-running stimulus |
| Endurance/race-distance priority | An easy longer run + an easy run; add or alternate a controlled quality role only when justified | Frequent faster work |
| Running-performance priority with stable history and manageable other load | One easy endurance run + one purposeful quality run | A separate third recovery/easy exposure |
| HYROX block already contains demanding running | Preserve easy running/endurance; decide whether the HYROX exposure serves the intended quality role | An additional standalone hard run |

Do not automatically replace pure running quality with any session named HYROX.
Inspect its running content. Across a block, roles can alternate; explain the
trade-off instead of compressing long, threshold, and fast work into both runs.

**Review/test:** changing only the priority or adding known hard HYROX running
should change the proposed role decision or produce a reason for retaining it.
With unknown history, do not invent a pace or assume readiness for quality work.

### R3 — Repetition and quality progression

> Select a quality family for the block objective, keep an identifiable reference
> workout, and record whether the next exposure repeats, progresses, reduces, or
> changes purpose. Use performed training and feedback, not a calendar tick, as
> the reason to progress. Avoid changing pace, work duration, recovery, and weekly
> volume together without an explicit justification.

**Heuristic:** begin by repeating a family for two or three exposures, then review;
this number is an inspectable design choice, not an evidence-derived minimum.
E01 does not prescribe an alternation cycle. The exact speed/endurance/HYROX
progression ladders remain for the next methods-level review. Existing template
names alone cannot prove a workout's intended adaptation.

**Review/test:** a skipped interval session is not a successful progression step;
a poor response can trigger repeat/reduce. Repeating useful work is not a diversity
failure, and changing only a workout title is not progression.

### R4 — Mileage and individual-session progression

> Base progression on recent completed running, data completeness, longest recent
> exposure, and recovery. Show both absolute and relative changes. Do not describe
> any weekly percentage as a proven safe increase, and do not automatically add
> mileage every week. When history is insufficient, ask for a recent baseline or
> propose a conservative familiar workload without claiming personalized calibration.

E03 does not validate the weekly 10% rule. E04 supports inspecting **single-run**
spikes separately. Proposed implementation later: display a review flag above
1.10 times the known longest run in the preceding 30 days, explicitly labelled an
observational reference, not a safety boundary or personal injury probability.
Absence of a flag below that value does not mean “safe.” Do not divide by zero or treat missing
activities as rest. The previous maximum may itself have been atypical.

**Heuristic:** normally change one main load dimension at a time; no mandatory
replacement percentage is proposed. A reduced or missed week should not reset
the baseline to a misleadingly small denominator. Older high mileage does not
authorize an immediate return to it.

**Review/test:** keeping a hypothetical 20 km weekly total while changing two runs
from 10 + 10 to 8 + 12 can still create a session-spike flag if 10 km is the known
30-day maximum. The flag is not a finding that the runner will be injured.

### R5 — Deload/recovery weeks

> Review recovery and response each week and at the block checkpoint. Propose
> reduced training stress when recent response, a demanding period, or known life
> constraints justify it. State which exposure is being reduced and why. A four-week
> planning horizon does not require a deload in week four.

E05 is coach consensus; E06 tested a week of resistance-training cessation, not
every reduced-load approach. Neither supplies a universal hybrid deload formula.
**Heuristic:** preferentially trim expendable volume/conditioning or impact while
retaining tolerable familiar practice; reduce intensity/frequency too when the
reason requires it. Do not merely relabel the same workload “deload.”

Preserve numeric targets unless the user changes them. If an appropriate reduction
cannot coexist with fixed work/targets, surface the conflict and propose options;
do not secretly lower targets or force training just to meet a count. Symptoms
suggesting injury or illness are not simply a routine deload problem: avoid
diagnosis and recommend qualified assessment when appropriate.

**Review/test:** an athlete feeling well in week four need not deload; repeated
poor response in week two must not wait for week four. Unknown recovery is not
positive recovery evidence. Exact automatic trigger thresholds remain unapproved.

### R6 — Tapering

> Use an event-specific taper only for a confirmed event and preparation context.
> Distinguish it from a general reduced-load week, and explain what performance
> is being prepared for. A goal deadline alone does not create a race entry.

E07 supports pre-event load reduction but not copying one percentage/duration
into every plan. Event-specific running/HYROX taper parameters remain unresolved.
Do not invent pre-taper overload, erase fixed commitments, or prescribe more
work merely because a race is approaching.

## Proposed wording: combined workload

### L1 — How many workouts can a person handle?

> Do not claim a universal weekly workout maximum or independently add the default
> quota of every sport. Start from recent tolerated training and the person's
> available time, priorities, experience, and recovery. Show what will increase,
> what remains stable, and what must be deferred.

This is an **evidence-informed heuristic**, not a capacity model. E08 concerns
adaptations, not a maximum safe frequency. E09 describes competition demands,
not how many HYROX workouts everyone should do. A brief technique practice and a
hard mixed conditioning session are not interchangeable units.

Track separate observations: running distance/time and harder segments;
strength sets/effort and movement patterns; impact/novelty; dance duration and
reported demands; subjective response. Unknown values stay unknown. A combined
session contributes to several descriptions but must not be counted twice as
two actual sessions. No invented universal fatigue score or readiness clearance.

**Review/test:** eight short/easy or technical sessions and eight demanding sessions
must not receive the same assessment solely because their counts match. Explicit
targets exceeding plausible current capacity need discussion, not automatic approval.

### L2 — Spacing and shared support work

> Protect priority workouts from avoidable nearby fatigue, including across
> Sunday/Monday. Prefer easier pairings for same-day training; if demanding work
> must cluster, make the compromise visible. Count strength, HYROX, dance, and
> plyometrics together when inspecting leg demand.

E08 does not support treating all strength/endurance combinations as harmful.
**Heuristic:** favour non-adjacent demanding leg days when feasible, but do not
present 24/48 hours as a universally required biological interval. Dates alone
cannot verify hourly separation. Unknown future commitments are not rest days.
Advisories must not move fixed sessions automatically.

Support exercises should generally occupy an existing suitable session rather
than create a new workout for each goal. This must not hide strenuous accessories
inside easy runs or Rest/Recovery entries. Higher demand requires honest labels.

### L3 — HYROX running and category counts

> Include known running within HYROX in total running exposure and combined
> demand, while keeping standalone running and compromised running distinguishable.
> Do not equate erg distance to running distance or guess missing segment distances.

**Engineering choice:** retain the current strength/HYROX category-day counting
contract until an explicit change is approved. Physiological exposure does not
silently satisfy an extra requested run day. If one activity file and one recorded
outcome describe the same performance, count it once; unknown linking is a data gap.
A run-station circuit is not automatically equivalent to a continuous run of the
same total distance. E09 informs the need to represent both components.

### L4 — Missed work and block adaptation

> Keep the original session and its skipped/unperformed history. Evaluate whether
> the remaining week should repeat, modify, replace, or drop the intended stimulus.
> Missing work creates no obligation to compress it into the remaining days.

This combines the existing history invariant with a **proposed heuristic**.
An unrecorded outcome is not automatically skipped or completed. Replacements
need explicit lineage and a reason; actual completion and response inform
progression rather than automatically advancing it.
If remaining capacity cannot satisfy exact targets, ask for a target/schedule
decision rather than inventing a past workout or silently accepting a shortfall.

## Illustrative weeks — not personalized prescriptions

No current mileage, equipment, event, or dance schedule has been confirmed for
this audit. These examples show the decision logic only; they do not establish
that the volume is appropriate for a particular person.

| Example | Mon | Tue | Wed | Thu | Fri | Sat | Sun |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Three runs; running priority; familiar strength and light dance | Rest | Quality run | Easy run + light technique dance | Familiar lower-body strength | Rest | Easy longer run | Low-demand upper/technique work, if already tolerated |
| Two standalone runs; HYROX block; hard mixed running already included | Easy run | Familiar lower-body strength | Light technique dance | Rest | HYROX mixed conditioning | Rest | Easy endurance run, length based on recent tolerance |

The second example has two standalone runs plus embedded running, not only two
running exposures. If HYROX were fixed on Saturday instead, review the Sunday
endurance dose and propose a change if needed; an easy label does not remove leg
demand. Neither example guarantees recovery without knowing dose and response.

Across a hypothetical four-week block: establish a familiar quality reference;
repeat it; progress one aspect only after satisfactory actual response; review
whether to continue, reduce, or change focus. A missed week interrupts this
sequence instead of automatically advancing it. This is not a fixed 3:1 cycle.

## Next batch: gym composition and dance support

These are research questions and candidate mappings, not completed prescription rules.

| Area | Candidate role to examine | Evidence boundary and next work |
| --- | --- | --- |
| HYROX beyond stations | Squat/hinge/single-leg strength, pushing/pulling, carries, aerobic work | E08/E09 support investigating capacities, not prove each exercise's race transfer. Extract protocols and define technique, strength, and conditioning session structures separately. |
| Running strength | Familiar compound lifting and appropriately selected calf work | E10 supports strength methods, not a mandatory exercise list. Reuse useful lower-body work before adding sessions; inspect dose and fatigue. |
| Plyometrics | Elastic/reactive qualities and running economy | E10 supports potential economy benefits. Define graded contacts, experience requirements, and fresh placement; dance impact is not free additional capacity. |
| Tibialis raises | Candidate ankle-dorsiflexor capacity accessory | No direct standalone running-benefit intervention identified here. Do not claim faster running or shin-injury prevention; review relevance and dose before making it compulsory. |
| Hip/core and foot exercises | Programme-specific capacity/control or prevention goals | E12/E13 have different results; extract exact protocols and distinguish supervised trial effects from an app-generated routine. |
| Dance | Strength, balance/control, power, and mobility appropriate to style | E11 supports supplemental conditioning generally. Confirm style and class demands; do not automatically treat dance as recovery or mobility as an unimportant goal. |

HYROX workout quality should be reviewed through purpose, work/rest structure,
effort, exercise order, station coverage across the block, and progression—not a
minimum exercise count. A small station-technique session may be intentional; a
conditioning prescription lacking rounds, recovery, or purpose needs revision.
Detailed sets/reps/load rules and exercise substitutions are **not approved in
this batch**. The user's positive lower-body-workout feedback argues for preserving
that working approach while examining overlap, not rebuilding it wholesale.

## Implementation boundary after review

Approval of this document would authorize a later specification discussion, not
silently change the app. Before implementation we still need to define actual
history coverage/deduplication, block/session-role state, policy version/reasons,
progression parameters, and how conflicts are presented. Keep current snapshots,
fixed-field protections, acceptance, and lineage. Future weeks remain provisional.

Store a decision's input facts, policy ID, assumption, and reason so explanations
can refer to what actually happened. Keep measured versus planned load distinct.
Never make a heuristic indistinguishable from a user constraint.

## Evaluation files: retain, without expanding this phase

The recently added evaluator, CLI, synthetic scenarios, tests, and usage guide
remain useful for before/after comparisons and constraint regressions. They are
offline and not used by production planning. No files were deleted: there is no
obsolete replacement or broken dependency to remove. Private generated reports
remain ignored and unchanged.

Current catalog caps/pattern findings are review heuristics, not approved training
policies. Retaining the evaluator does not approve those caps. Its tests establish
software behaviour, not coaching validity. Later, attach approved policy IDs and
add cross-week examples; do not gate this audit on a user scoring historical plans.

## Your review

For each ID, reply **agree**, **change**, or **question**; comments in this file
are also fine. No need to assess all the papers yourself. We will resolve objections
and mark decisions explicitly before changing prompts, rules, or code.

Start with R1/R2 (run roles), R4 (progression), R5 (deload), and L1 (total workload).
Please also confirm dance styles/frequency, recent actual running, strength
experience/equipment, and any event/date before we turn examples into personal
recommendations. Existing profile notes may be stale; no private health details
have been copied into this review document.
