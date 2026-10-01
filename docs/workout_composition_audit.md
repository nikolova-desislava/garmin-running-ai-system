# Workout composition — review draft, batch 2

Date: 2026-09-30. **For review only: no planner, library, or database changes.**

Update 2026-10-01: the user reviewed this direction positively. The next
[implementation specification](training_context_multiweek_plan.md) puts personal
inputs in the application and derives history automatically; it does not require
repeated chat prompts. These example doses remain heuristics, not activated rules.

This follows the [first policy audit](training_policy_audit.md). Read this file
first; [source notes](workout_composition_evidence.md) explain the research and
its limitations. You are reviewing product choices and workout clarity, not being
asked to act as a coach or certify scientific validity.

## Proposed decisions

| ID | Proposed rule | Basis |
| --- | --- | --- |
| C1 | Select running purpose first; repeat a recognizable workout family before changing it | Evidence-informed heuristic; three-run structure is also your preference |
| C2 | Distinguish HYROX strength, technique, and conditioning; prescribe appropriate work/rest and effort for each | Composition heuristic, informed by event demands |
| C3 | Reuse useful gym work across goals; do not add a separate accessory programme for every sport | Workload/engineering heuristic |
| C4 | Make dance support depend on style and actual class demands | Evidence-informed heuristic; style-specific transfer remains uncertain |
| C5 | Progress from recorded response across weeks, not from elapsed calendar weeks | Product policy informed by training principles |

The exact examples below are **proposed templates, not trial-proven optimal
workouts or a personal programme**. Entry assumptions: healthy adult, familiar
movements, consistent recent training, and adequate recovery. If these are not
known, the planner should disclose the uncertainty and use an introductory option
or ask for essential information. Unfamiliar loaded/plyometric movements need
technique instruction. Persistent pain is not a cue to add corrective exercises
automatically; it warrants appropriate professional assessment.

## What needs improving in the current repository

- [Running templates](../knowledge/workout_library/running_workouts.yaml) already
  contain useful session families. They lack a controller that remembers actual
  exposures and decides whether to repeat, progress, or reduce them.
- [Strength/HYROX templates](../knowledge/workout_library/strength_hyrox_workouts.yaml)
  already distinguish technique, strength, and conditioning. Preserve this and
  the lower-body work you liked. However, even station technique and conditioning
  receive `target_hard_sets`; technical attempts, circuit rounds, and demanding
  lifting sets are not interchangeable doses.
- [Planner output](../garmin_training/planner_output.py) supports concrete
  exercises and free-text running structure. It does not provide a typed circuit
  hierarchy or independently check interval/circuit dose arithmetic. Existing
  validation primarily establishes input/lifecycle correctness, not training quality.
- [Prompt assembly](../garmin_training/planning.py) exposes library set targets.
  Library guidance, prompt wording, and later validation must agree. Changing one
  paragraph without aligning these would leave contradictory instructions.

No rewrite of scheduling, snapshots, acceptance, or lineage is proposed.

## C1 — Running sessions with a repeatable purpose

### Choosing the weekly roles

Retain batch 1: with three requested runs, prefer easy + easy-long + one quality
run when history and recovery support it. This is not a scientifically established
universal optimum. “Long” is relative to the athlete's recent training.

With two runs, use the trade-offs below rather than compressing three jobs into
two demanding sessions:

| Context | Candidate pair |
| --- | --- |
| New/returning runner or reduced recovery | Two easy runs, potentially different lengths |
| Endurance priority | Easy-long + easy; introduce controlled quality only when justified |
| Running-performance priority with stable history | Easy endurance + one goal-specific quality family |
| Demanding HYROX session already contains substantial running | Often two easy standalone runs; assess whether embedded running actually supplies the desired quality stimulus |

Interval training can improve running performance, but the evidence reviewed
does not establish the ideal hard-session frequency within this hybrid schedule.
Even a small frequency trial found no significant difference in changes between
its frequency groups; it cannot establish that everyone needs two hard runs.
[W01](workout_composition_evidence.md#w01--running-interval-training),
[W02](workout_composition_evidence.md#w02--hiit-frequency-not-a-hybrid-training-quota).

### Examples to review

Here, **RPE** is perceived effort on a 0–10 scale. It is an approximate cue, not
a measured lactate threshold or a prescribed heart-rate zone. No pace or heart
rate should be invented from the exploratory performance model.

| Family and purpose | Illustrative prescription | Repeat/progress/reduce options |
| --- | --- | --- |
| Controlled sustained work: practise maintaining a challenging but controlled effort | 10 min easy warm-up; **3 × 5 min** at approximately RPE 6–7, with **2 min easy jogging between repetitions**; 8 min easy cool-down. **37 min total** | Repeat unchanged; if response supports it, 3 × 6 min = 40 min total; reduce to 2 × 5 min = 30 min total |
| Faster aerobic intervals: a different quality stimulus, not sprinting | 10 min easy warm-up; **5 × 2 min** at approximately RPE 8, with **2 min easy jogging between repetitions**; 8 min easy cool-down. **36 min total** | Repeat unchanged; potentially 6 × 2 min = 40 min total; reduce to 4 × 2 min = 32 min total |
| Easy endurance: accumulate tolerable easy running | Conversational effort, often approximately RPE 2–4; choose duration from recent actual runs | If 40 min is familiar, repeat it; a later 45 min run is an example of a possible change, not a default increase or guaranteed-safe step |

These numerical combinations are our **heuristics**, not protocols proven best
by W01/W02. Recovery occurs between repetitions: N repetitions have N−1 recovery
intervals here. Warm-up can be extended for individual needs, changing the total.
Do not force a faster pace to fit a fixed duration or distance.

Proposed wording:

> Select a quality-session family for the current block's purpose. Prefer two
> or three comparable exposures before switching for variety, unless response,
> priorities, or circumstances justify a change. Review after each exposure.
> Progress one dimension at a time; repeating or reducing is a valid decision.

Two or three exposures is a review default, **not a biological deadline**. It
means completed exposures, not automatically two or three calendar weeks.
Threshold-like work and faster intervals need not alternate every week. A block
can emphasize one, then change emphasis with a stated reason.

A 1 km race segment does not prove that 1 km intervals are the optimal HYROX
workout. Keep standalone running quality and running-under-station-fatigue as
distinct choices, even when both use intervals.

## C2 — HYROX gym workouts that make sense

The official event alternates eight 1 km runs with eight stations; that defines
competition, not the required contents of every gym session.
[Official 2026/27 singles rulebook](https://maintain.hyrox.com/rulebooks/HYROX_RulebookSingles_EN.pdf).

The available HYROX studies help describe race demands and health problems, but
do not establish a best gym programme or a universal safe weekly session count.
[W04–W06](workout_composition_evidence.md#w04--hyrox-rules-are-not-training-doses).

### Three purposes, three different prescriptions

These are alternatives to select within available gym sessions, **not three
extra workouts to add every week**. All doses and time ranges below are illustrative
heuristics. Set-up, pace, and equipment availability affect elapsed duration.

**A. Strength support — approximately 45–65 minutes**

Purpose: develop force capacity while preserving usable running recovery.

1. Warm up for approximately 8–10 minutes, including preparation sets as needed.
2. One familiar main squat **or** hinge: 3 × 5–6, leaving 2–3 good repetitions in
   reserve; rest 2–3 minutes between working sets.
3. One upper-body push: 2 × 8; one upper-body pull: 2 × 8–10; approximately
   2–3 repetitions in reserve, resting 90 seconds between working sets.
4. Farmer carry: 3 × 30 m with a controllable familiar load; rest 60–90 seconds.
5. Optional brief station practice only if time and fatigue permit. Omit it if it
   would turn the session into an additional conditioning workout.

**RIR** means repetitions in reserve, not RPE. Use known manageable loads, not
invented kilograms or untested maximums. General resistance-training evidence
supports productive work without obligatory failure; it does not validate this
exact HYROX combination. [W03](workout_composition_evidence.md#w03--general-resistance-training).

This example does not replace every lower-body session. Keep an existing useful
lower-body prescription where appropriate and adjust overlapping work, rather
than automatically adding this on top. It is not a complete hypertrophy programme.

**B. Station technique — approximately 25–35 minutes**

Purpose: practise familiar station execution without racing the clock.

- Approximately 8 minutes of warm-up and preparation.
- Row: 3 × 250 m at controlled effort, approximately RPE 4–5; 60–90 seconds rest.
- Farmer carry: 3 × 20–30 m, stopping before posture or grip deteriorates;
  approximately 60 seconds rest.
- Wall balls: 3 × 6–8 with a familiar manageable load and controlled execution;
  60–90 seconds rest.

Perform blocks separately; these are not three continuous circuit rounds. Adjust
the content if any movement is unfamiliar. Choose other stations to address
specific needs over subsequent weeks. Do not call all these sets “hard strength
sets”, and do not force easy technique work to meet a minimum hard-set target.

**C. Controlled run/station conditioning — approximately 30–40 minutes**

Purpose: practise transitioning from running to station work and back while
keeping execution controlled.

- 10 minutes easy warm-up and movement preparation.
- **Three rounds:** 500 m run → 250 m row → 40 m farmer carry.
- **Two minutes recovery between rounds**; transitions within each round are
  unhurried, with extra rest if needed. Aim for controlled effort, approximately
  RPE 6–7, rather than racing or reaching failure.
- 5 minutes easy cool-down.

Main-work totals: **1.5 km running, 750 m rowing, 120 m carrying, four minutes of
between-round recovery**. Total time remains an estimate, not a validated promise.
An introductory alternative is two rounds. Repeating three rounds is valid;
subsequent progression should change only one component after reviewing response.

Three movements can form a coherent workout. The failure is an unexplained or
incomplete dose—not simply having fewer exercises. This session alone does not
cover all HYROX demands. Across a block, explicitly review missing station skills,
available equipment, strength work, and running; no full race simulation is required
every week. Division-specific race loads must be confirmed rather than assumed.

### Supporting exercises beyond stations

Proposed mappings below are **capacity-based interpretations**, not demonstrated
exercise-by-exercise HYROX race improvements:

| Exercise family | Intended role | Limitation |
| --- | --- | --- |
| Squat, split squat/lunge | Leg strength relevant to loaded squatting/lunging and pushing | Does not reproduce sled friction or prove sled performance transfer |
| Familiar hinge | Hip/posterior-chain strength | Not interchangeable with technical station practice |
| Rows/pulldowns and presses | Upper-body pulling/pushing capacity | Erg technique and repeated wall-ball execution still require specific practice |
| Loaded carries | Grip, carrying capacity, posture under load | Extra grip work may overlap dance or other gym demands |

Not all families belong in every workout. Substitutions should state what they
preserve and lose; a leg press is not an equivalent sled simulation.

### How many gym sessions?

No universal maximum follows from these studies. Frequency depends on current
tolerance, duration, effort, running, dance, recovery, and priorities—not labels.

Candidate **allocations**, not physiological limits:

- Two gym slots: retain useful strength work; choose the other session's main
  purpose from HYROX strength, technique, or conditioning according to need.
- Three slots: consider distributing strength and station work, with a third
  upper-body/technique emphasis when suitable. A third slot is not automatically
  another hard lower-body circuit.
- A hard HYROX workout plus quality running plus heavy lower-body work requires
  a combined-load review. Do not independently maximize all three.

Fixed requests remain fixed. If an exact target and the proposed training policy
conflict, show the trade-off; do not silently lower the target or claim the week
is safe merely because the calendar fits it. Date-only spacing is approximate.

## C3 — Gym support for running without accessory overload

Strength-training methods, including heavy resistance and plyometrics, can improve
running economy in studied groups. This does not establish a mandatory exercise
list for every runner. [Batch 1 E10](training_policy_evidence.md),
[W07](workout_composition_evidence.md#w07--running-strength-trial-context).

The following is a **menu**, not a checklist. Doses are proposed introductory
examples, not independently validated prevention programmes.

| Option | Intended purpose and evidence boundary | Example and placement |
| --- | --- | --- |
| Existing compound strength | General force capacity; strongest support is for training methods, not one universally best lift | Reuse suitable squat/hinge work already scheduled; no duplicate “runner strength” session |
| Straight- or bent-knee calf raise | Plantar-flexor capacity; no promise that this isolated dose prevents injury | Initially choose one variation: 2 × 8–12 controlled reps, about 3 RIR, 60–90 s rest, after main gym work |
| Tibialis raise | Dorsiflexor capacity; no isolated healthy-runner performance/prevention trial identified in this audit | Optional 1–2 × 12–20 controlled reps, avoiding failure, after gym work; not mandatory and not treatment for shin pain |
| Familiar low-amplitude jump/pogo drill | Reactive/elastic work; broader plyometric evidence does not validate this exact dose | For someone already familiar: one drill, 2 × 8 landings, 60–90 s rest, initially one weekly exposure; after warming up and before fatiguing lifting |
| Controlled step-down or balance task | A selected control/capacity goal; not a guaranteed injury-prevention intervention | Optional 1–2 × 6 controlled step-downs per side, replacing an accessory rather than appending a new programme |

For jump logging, one bilateral landing is one landing event; do not silently
mix this convention with studies counting contacts per foot. The example is not
a required minimum effective dose. Choose a lower-demand familiar alternative
when jumping is unsuitable; do not prescribe unfamiliar jumping through pain.

Dance jumps and station burpees already contribute impact. Low duration does not
make accessory work free of fatigue. Hip/core and foot-training trials have
programme-specific and differing results; their findings must not be attributed
to a random isolated exercise. [Batch 1 E12/E13](training_policy_evidence.md).

## C4 — Dance is training, not automatically recovery

A recent synthesis found strength/power benefits from supplemental resistance
training in dancers, but heterogeneous studies and risk of bias limit precise
prescriptions. It does not justify adding several conditioning sessions to an
already full schedule. [W08](workout_composition_evidence.md#w08--dance-conditioning).

First establish style, frequency, jumping, lower-leg demand, grip/upper-body demand,
and whether the class is technical or physically demanding. Candidate mappings
are hypotheses to individualize, not proven style-specific protocols:

- Jump-heavy classes: review landing/plyometric overlap and calf demand.
- Balance/heel-intensive work: consider ankle control and calf capacity.
- Grip/upper-body-heavy dance: account for overlap with carries and pulling.
- Mobility/flexibility goals: allocate explicit appropriate range-of-motion work;
  do not pretend ordinary strength training necessarily fulfils a flexibility goal.

Example: a 10–15 minute support block might contain calf raises 2 × 10 and
controlled step-downs 2 × 6 per side with recovery, **replacing** other accessories.
It is not a validated dance-injury prevention routine. Put unfamiliar fatiguing
work away from important classes/performances and use comfortable, controlled
movement rather than forcing range.

One gym exercise can support multiple goals, but its physical dose is counted
once. Goal contribution should be a stated rationale, not an invented percentage
improvement in running, HYROX, or dance.

## C5 — Connect this to multiweek planning next

Multiweek planning remains the next implementation direction once this review is
resolved. Do not build months of detailed workouts before establishing these
small pieces of state:

1. **Baseline and coverage:** recent actual running and relevant gym/dance history,
   with explicit gaps. Unknown is not zero; planned work is not performed work.
2. **Block purpose:** priority, relevant event/date, selected session families,
   and provisional future emphasis. A four-week view need not mandate a fourth-week
   deload; recovery and race taper are separate decisions from batch 1.
3. **Exposure state:** what was prescribed, actually completed/changed/skipped,
   response, and whether progression is supported. Keep existing lineage.
4. **Decision record:** policy/version, input facts, assumptions, alternatives,
   and reason for repeat/progress/reduce/replace/drop. Missing feedback is not
   proof of successful adaptation.
5. **Dose representation:** work, rest, repetitions/rounds, units, and embedded
   running. Count HYROX running toward physical load without silently changing
   the existing strength/HYROX weekly-target category.

Illustrative sequence: first completed quality exposure → repeat to observe
response → extend slightly **if** completion, recovery, history, and surrounding
work support it. If an exposure is missed, preserve the skipped record and decide
whether its purpose still belongs later; do not advance progression automatically
or create catch-up debt. Never rewrite Tuesday as though it was always Friday.

Weekly accept/reject remains authoritative; future weeks are provisional. Preserve
fixed fields, performed sessions, immutable snapshots, stale-input checks, and
version lineage. No new ML prediction or RAG system is necessary for this slice.

## Checks to add when implementing approved rules

Keep the existing offline evaluation baseline. Extend it with focused cases,
not a new grading framework that asks you to score workouts as a coach:

- Three-run and conditional two-run role selection, including demanding HYROX.
- Exact arithmetic for intervals, between-repetition recovery, and circuit totals.
- Technique sessions not forced to satisfy hard-set minimums.
- Repeated families with permitted variation; diversity must not penalize useful repetition.
- Progression held after missed work or insufficient history; reduction with relevant fatigue.
- Dance/plyometric and running/HYROX overlap, including previous/next-week boundaries.
- Fixed targets/requests causing explicit conflicts rather than silent rewrites.
- An explanation tracing to real input facts and policy IDs, without claiming
  that a proposed example is a study-validated personal prescription.

These establish software behaviour and explanation grounding, **not** proof of
better health or race performance. Later compare frozen before/after proposals
for completeness and coherence; obtain qualified coaching review for stronger
claims about prescription quality.

## Your review and the next action

Review **C1–C5**, especially the three HYROX examples and the repeat/progress
approach. Tell me what feels unclear, impractical, or unlike the product you want.
You do not need to research the exercises yourself.

After agreement, the next step is a small implementation specification combining
these approved composition policies with a minimal multiweek progression layer.
Before personalizing its defaults, confirm recent actual training, equipment,
dance demands, and any event/date. This draft does not activate policies, edit
workouts, delete evaluation files, or authorize a commit.
