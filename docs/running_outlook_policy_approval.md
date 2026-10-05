# Running outlook policy — approved Stage 2 boundary

Approved: 2026-10-04. Stage 2 introduced the contracts and read-only preview. Stage 3
now applies the conservative initial subset documented below to a persisted four-week
outlook and copies its actionable Week 1 runs into the existing weekly planner. The
outlook builder makes no model call and does not accept workouts.

This policy turns the shared-outlook architecture into a first running-policy
boundary for general improvement. It records the product choices agreed in review,
separates research-supported principles from coaching heuristics, and identifies
the numerical pace work that still needs a focused review before activation.

The four-week view remains a rolling outlook. It is not a physiological training block,
does not require a fourth-week deload, and does not assume fitness improves each
week. Week 1 is the actionable proposal. Weeks 2–4 may show equally detailed
workouts, but remain provisional and are accepted one week at a time.

## Decisions already agreed in discussion

1. The initial goal is **general running improvement**, rather than a race-specific
   5K, 10K, half-marathon, marathon, or HYROX running plan.
2. Workout variation must have a stated training reason. Novelty alone is not a
   reason to change a useful workout.
3. A small reviewed template library may vary session structure while preserving
   the intended stimulus and controlling the combined dose.
4. Prescriptions should show both a pace range and effort/RPE guidance when a
   suitable current benchmark exists. Effort governs when weather, terrain,
   recovery, or conditions make the pace inappropriate. With no suitable benchmark,
   use effort guidance without inventing a pace.
5. The first version prescribes segments, distances or durations, repetitions,
   recoveries, pace and effort. It does not choose treadmill versus outdoors or
   require the user to maintain venue preferences. A user can request an AI revision.
6. A dated self-reported benchmark is optional. The outlook may occasionally
   propose a controlled benchmark workout when it fits the week; it replaces a
   demanding session rather than being added on top.
7. Routine adaptation will use the existing Completed/Changed/Skipped and
   Felt strong/Neutral/Felt weak feedback in Stage 4. Stage 3 freezes those facts in
   state but does not yet change the next revision from them. Detailed actual
   quantities remain optional.
8. All four weeks should display concrete workout details. Weeks 2–4 are visibly
   provisional, and a rolling revision preserves previously shown future workouts
   unless a factual change or explicit planning reason justifies changing them.

## Evidence boundary

The research supports combining substantial low-intensity running with a smaller
amount of purposeful threshold/high-intensity work, but does not establish one
universal distribution for a low-frequency hybrid athlete. It also supports both
continuous and interval methods; it does not prove that a particular ladder,
dropset, hotspot, or weekly rotation is uniquely superior.

Relevant reviewed sources:

- [Running intensity-distribution systematic review](https://pubmed.ncbi.nlm.nih.gov/34749417/): supports a high proportion of low-intensity running and a smaller amount of threshold/high-intensity work, with important classification limitations.
- [Recreational-runner intensity-distribution comparison](https://pubmed.ncbi.nlm.nih.gov/33344993/): different distributions both improved measured outcomes; this argues against one universally best mix.
- [HIIT in recreational runners systematic review](https://pubmed.ncbi.nlm.nih.gov/30356547/): interval training can be useful, usually alongside continuous running, but does not determine the ideal hybrid-athlete dose or rotation.
- [Interval versus continuous training meta-analysis](https://pubmed.ncbi.nlm.nih.gov/31606879/): both methods belong in training; programme duration, athlete capacity and interval dose affect results.
- [Subjective intensity-method review](https://pubmed.ncbi.nlm.nih.gov/35507232/): RPE and the talk test are practical intensity tools when laboratory anchors are unavailable.
- [Single-session distance cohort](https://pubmed.ncbi.nlm.nih.gov/40623829/): supports inspecting an individual run against the longest recent run, but does not create a personal safety threshold or validate the weekly 10% rule.
- [Individualized recreational-runner trial](https://pubmed.ncbi.nlm.nih.gov/35975912/):
  used recovery-informed 5% increases and 25% reductions and supports adapting load
  direction to recovery; it does not establish one universal percentage.
- [Weekly-distance progression cohort](https://pubmed.ncbi.nlm.nih.gov/25155475/):
  did not find a universal injury difference at the conventional 10% boundary and
  reinforces treating exact weekly percentages as coaching heuristics.
- [World Athletics long-run example](https://worldathletics.org/news/news/cherop-returns-to-scotiabank-toronto-waterfro): documents faster finishes in established coaching practice; it is coaching evidence, not proof that fast-finish long runs are superior.
- [World Athletics speed-training guidance](https://worldathletics.org/personal-best/performance/speed-training-endurance-runners-benefits-limits): supports purposeful faster running and highlights its need for controlled introduction.

Accordingly, this policy labels exact template selection and progression as a
reviewable coaching heuristic. It must not describe every concrete workout as
scientifically proven.

## Information used for decisions

The policy does not depend on automatic Garmin activity linking.

| Information | Use | Must not imply |
| --- | --- | --- |
| Exact weekly targets and dated commitments | Authoritative count and scheduling constraints | Physiological tolerance or completion |
| Saved recent mileage, frequency and longest run | Primary starting baseline until linked history exists | Observed training or guaranteed current capacity |
| Dated actual/estimated benchmark | Optional pace calibration | A future goal or automatic weekly improvement |
| Accepted prescriptions and prior outlook | Continuity and comparison with what was planned | That the planned dose was performed |
| Completion and lightweight feedback | Adherence, response and reasons to review | Actual distance, pace, repetitions or intervals |
| Optional manually recorded actual quantities | Additional evidence that can strengthen a decision | A required logging workflow |
| Future strength, HYROX, dance and other commitments | Scheduling and combined-demand context | Completed historical load |

When actual quantities are missing, planned progression may still compare one
prescription with the next, but the reason must say **plan-to-plan change; actual
dose unknown**. Completion without quantities can support cautious continuity,
but cannot prove that a numerical dose was tolerated as written.

## Weekly run-role policy

The user's numeric target remains authoritative. These are candidate role defaults,
not hidden changes to the requested count.

| Requested runs | Proposed starting allocation |
| --- | --- |
| 0 | No generated run. Known embedded HYROX running remains exposure context only. |
| 1 | Easy/endurance by default. Use a quality or benchmark role only when it serves the current emphasis and the rest of the week supports it. |
| 2 | Returning/reduced recovery: two easy runs. Endurance emphasis: easy plus easy-long. Stable running-performance emphasis: easy/endurance plus one controlled quality session. Known demanding HYROX running can favour two easy standalone runs. |
| 3 | Prefer one easy run, one predominantly easy longer run, and one controlled quality run when baseline, recovery and combined load support them. |
| 4+ | Preserve the core roles and normally add easy aerobic running. Additional runs do not automatically create additional hard sessions. |

“Long” is relative to the saved recent baseline and longest run. A beginner or
returning runner does not receive a long run merely to fill a label.

## Session role and intensity exposure are separate

Each run has one primary role and one or more segment-level intensity exposures.
This resolves the false choice between calling a progressive or hotspot run either
a long run or a quality session.

For example:

```text
Primary role: long run
Segments: easy 25 min → controlled moderate 15 min → easy 15 min
Exposure: 40 min easy + 15 min moderate
Overall demand: moderate, controlled; not all-out
```

The session remains a long run. Its faster section also contributes to weekly
moderate/harder running exposure. A separate interval session is not automatically
forbidden, but the planner must consider both exposures and the surrounding
strength, HYROX and dance demand. Long-run and faster-segment distances are subsets
of total running distance and are never added twice.

## Initial template library

Templates define ordered segments and arithmetic. The LLM may select or adapt an
eligible template; Python calculates totals and rejects inconsistent doses.

### Easy/endurance

- **Comfortable easy:** continuous conversational running.
- **Short easy/recovery:** shorter, lower-demand aerobic running when the requested
  run count remains feasible but recovery argues against more load.
- **Steady aerobic:** still controlled and below quality effort; used only when the
  distinction from easy is supported by an effort description.

### Long-run structures

- **Comfortable long:** predominantly easy throughout; the default long-run form.
- **Progressive long:** starts easy and gradually reaches a controlled moderate
  finish. The faster finish is never prescribed as an all-out effort.
- **Hotspot long:** easy running before and after one controlled faster section in
  the middle. Its purpose and segment exposure must be explicit.

Progressive and hotspot variants are coaching templates rather than separately
proven superior methods. Select them when controlled pace practice or a moderate
endurance stimulus is useful and the week can absorb it. Do not use them merely
to make every long run different.

### Controlled quality structures

- **Continuous controlled tempo:** one sustained work segment.
- **Cruise/long intervals:** repeated longer controlled segments, such as kilometre
  or multi-minute repetitions, separated by short easy recovery.
- **Faster aerobic intervals:** shorter work segments at a higher but controlled
  effort, with sufficient recovery to preserve the intended execution.
- **Mixed-length intervals:** ladders, pyramids or dropsets such as
  200–400–800–400–200 m. Each step has an explicit pace/effort and recovery; the
  structure must serve a stated purpose instead of being selected for novelty.
- **Fartlek:** time-based faster/easier segments when exact distance control is not
  useful. It has the same dose accounting as a structured interval workout.
- **Benchmark:** a controlled time trial or assessment replacing the week's
  principal quality demand.

Maximal sprinting is outside the initial library. Faster work is controlled and
receives a 1–2 km warm-up, an exactly 1 km cool-down when distance is known, and
timed walking recovery. The initial recovery mapping is 45 seconds after 200 m,
60 seconds after 400 m, 90 seconds after 800 m and 120 seconds after kilometre-plus
work. Walking recovery is a timed instruction and is excluded from running distance.
For interval sessions, the distance split is warm-up → work repetitions → cooldown;
an easy running extension is not inserted between the warm-up and work. Repetition
counts absorb the quality-distance requirement. Tempo pace ranges use the faster end
of the supported benchmark-derived range while remaining slower than interval work.
Scheduled recovery weeks retain a smaller quality dose; adverse recovery context may
replace quality with easy running.

## Purposeful variation and progression

Selection follows this order:

1. Choose the current development emphasis: consistency/aerobic endurance,
   controlled stamina/threshold, or faster aerobic running/economy.
2. Determine the eligible weekly roles from the requested count, current baseline,
   recovery and known combined demand.
3. Select a template whose purpose matches the emphasis and whose total dose fits
   the week.
4. Compare it with the prior outlook and prescription. Record whether the action is
   `introduce`, `repeat`, `maintain`, `progress`, `reduce`, `replace`, or `drop`.
5. Change the structure only when the new structure better serves the intended
   stimulus, progresses one controlled dimension, manages fatigue, provides a
   planned complementary stimulus, or responds to new facts.

Novelty is a final tie-breaker between otherwise equally suitable prescriptions,
not an independent objective.

The main progression dimensions are independent:

- Total weekly running distance or duration
- Run frequency
- Long-run distance or duration
- Moderate/hard segment exposure
- Repetition count
- Work-segment length
- Recovery duration/type
- Pace or effort range
- Session structure

Normally progress one main dimension at a time. More than one may change only with
an explicit reason and a combined-dose check. No dimension advances because a
calendar week elapsed.

### Examples of useful structural variation

These illustrate relationships, not personal prescriptions:

- A controlled-stamina emphasis might move from shorter cruise intervals to
  longer cruise intervals while keeping total work and effort similar, then use a
  continuous controlled segment when the prior response supports it.
- A faster-aerobic emphasis might use equal repetitions first, then a mixed-length
  ladder whose shorter segments are faster and longer segments are controlled.
  Total work, recovery and pace bands must still be calculated.
- A comfortable long run may become progressive when the plan intentionally adds
  a controlled finish. A hotspot version may instead place that controlled work
  in the middle and return to easy running. Both remain long runs with embedded
  moderate exposure.

These changes are useful only when they preserve or deliberately change the
training purpose. Renaming a workout is not progression.

## Adaptation from lightweight feedback

| New information | Permitted interpretation | Candidate response |
| --- | --- | --- |
| Completed + neutral/strong, actual dose unknown | The run occurred; exact prescribed dose is unconfirmed | Preserve continuity; repeat or make only a cautious plan-to-plan change |
| Completed + explicit actual quantities | Known quantities may support comparison | Repeat, maintain or progress one dimension when the rest of the context supports it |
| Changed | Only explicitly entered actual facts are known | Reassess the intended stimulus; usually repeat, reduce or replace |
| Skipped | No successful exposure | Preserve history; repeat, replace or drop without catch-up mileage |
| Felt weak / poor recovery | Subjective response, not diagnosis | Reduce, replace, move or request review |
| New benchmark | Updated performance observation | Recalculate eligible pace guidance after validation; do not rewrite prior prescriptions |

Felt strong alone does not establish a faster capability. Missing recovery is not
positive recovery evidence.

## Distance policy

- Use persistent stages across rolling outlooks: establish, build, recovery and
  return. The stage belongs to the dated trajectory and does not restart merely
  because a later week becomes Week 1.
- The first stable build uses a 10% plan-to-plan increase; later stable builds may
  use up to 12%, rounded to the nearest 0.5 km. Scheduled recovery weeks reduce the
  latest build peak by 20%; adverse recovery context may reduce it by up to 30% and
  replace quality with easy running. Return weeks resume from the pre-recovery peak
  rather than adding missed distance.
- For a normal three-run generated week, keep the quality session at 25–35% of
  weekly distance and the long run at 35–45%; the easy run receives the remainder.
  These are dose-shape bounds, not a reason to rewrite an explicitly fixed calendar
  quantity.
- Until explicitly recorded actual distance or an updated saved baseline supports a
  new ceiling, cap this deterministic trajectory at 20% above the saved self-reported
  baseline. Completion status supports continuity but does not prove the kilometres
  were completed.
- Compare weekly total and each individual run separately, in absolute and relative
  terms where a non-zero baseline exists.
- A run above 110% of the known longest run in the preceding 30 days receives the
  observational review flag described in the existing evidence audit. This is not
  a hard safety boundary, clearance below it, or a personal injury prediction.
- Missing history does not mean zero training. Use the saved self-reported baseline
  and disclose the limited calibration.
- A missed or reduced week does not create repayment distance and does not reset the
  baseline to an artificially low denominator.
- Older high volume does not authorize an immediate return to it.

The first implementation should represent proposed absolute and relative changes
and the review flag. It should not silently invent a universal safe volume ramp.

## Pace and effort policy

Every work segment contains an effort target. A pace range is added only when a
supported, current benchmark-to-training-pace policy can produce it.

The pace system must preserve four distinct values:

1. Current capability observation: dated actual or estimated benchmark.
2. Planned segment pace/effort: the prescription.
3. Actual completed pace: optional observation, never copied from the prescription.
4. Future goal pace: motivation/goal context, never treated as current capability.

Proposed product heuristics:

- Prefer an actual benchmark over an estimate when both are current and comparable.
- Treat an actual race/time-trial benchmark as current for up to 12 weeks and an
  estimate for up to six weeks. These windows are reviewable product heuristics,
  not physiological laws.
- When stale or absent, omit calculated pace ranges and retain RPE/talk-test cues.
- Effort takes priority over pace in materially adverse weather, hilly terrain,
  unusual fatigue or poor recovery.
- Do not derive pace from weekly mileage, a future goal, subjective feeling alone,
  or the exploratory performance model.

### Online formula review and recommendation

Three candidate methods were compared:

| Method | Inputs | What it supplies | Decision |
| --- | --- | --- | --- |
| Riegel power law | One race result | Equivalent race-time estimates | Do not use as the training-pace engine. It predicts performance at another distance but does not independently define easy, threshold or interval intensity. |
| Critical speed / D-prime | Normally at least two suitably separated maximal performances, or a dedicated test | A model of the heavy/severe boundary and finite work above it | Strong future option after multiple reliable performances are available. It does not fit the current one-benchmark, low-burden input contract. Reviews also report material protocol/model variation. |
| Daniels–Gilbert performance model, commonly presented as VDOT | One recent race or time-trial result | A performance index, equivalent performances and conventional easy/threshold/interval/repetition guidance | **Recommended for the first transparent pace policy**, always paired with effort and its limitations. |

Sources for this choice:

- The [official V.O2 calculator](https://vdoto2.com/calculator/) accepts one recent
  or estimated race result and publishes the purpose, intensity and workout form
  for its pace categories.
- The [Daniels/Gilbert equations](https://sources.debian.org/src/goldencheetah/4.0.0~DEV1607-2%2Bdeb9u1/src/Metrics/VDOTCalculator.cpp)
  are available in an inspectable implementation; the original model comes from
  *Oxygen Power* (1979).
- A small direct evaluation in collegiate and recreational runners found the
  calculated threshold pace usable in both groups, while calculated interval pace
  underestimated laboratory VO2max pace in the recreational sample. It also showed
  that the performance index is not a laboratory VO2max measurement.
  [Study record and results](https://pubmed.ncbi.nlm.nih.gov/28426511/).
- Critical speed can individualize high-intensity prescription, but reviews describe
  deriving it from multiple performances/tests and note that protocol and model
  choices affect the estimate.
  [Applied review](https://pubmed.ncbi.nlm.nih.gov/27197057/) and
  [2026 scoping review](https://pubmed.ncbi.nlm.nih.gov/41931241/).

The proposed local, versioned calculation is:

```text
v = benchmark velocity in metres/minute
t = benchmark time in minutes

oxygen_cost(v) = -4.60 + 0.182258v + 0.000104v²
sustainable_fraction(t) =
    0.8 + 0.1894393e^(-0.012778t) + 0.2989558e^(-0.1932605t)

performance_index = oxygen_cost(v) / sustainable_fraction(t)
```

For a target model intensity `f`, solve the positive root of
`oxygen_cost(v) = f × performance_index`, then convert `v` to min/km. This is a
performance-derived coaching model, not a measurement of the athlete's VO2max,
lactate threshold or guaranteed sustainable speed.

The percentages below are percentages of that **modeled performance index on the
Daniels–Gilbert oxygen-demand scale**. They are not percentages of race pace,
running speed, maximum heart rate, or a laboratory-measured VO2max. For example,
75% means that the formula solves for the running speed whose modeled oxygen cost
is 75% of the performance index; it does not mean running at 75% of 5K speed.

RPE means **rating of perceived exertion** on a 0–10 scale:

| RPE | Practical meaning |
| --- | --- |
| 0–1 | Rest or extremely light movement |
| 2–3 | Easy, relaxed and conversational |
| 4–5 | Moderate and controlled; talking is still possible but less comfortable |
| 6–7 | Challenging but sustainable controlled work |
| 8 | Hard, focused interval work; not all-out |
| 9 | Very hard short work with substantial recovery |
| 10 | Maximal/all-out; excluded from the initial policy |

Recommended first-version bands:

| Segment purpose | Model intensity | Required effort cross-check | Use |
| --- | --- | --- | --- |
| Easy / warm-up / cool-down / comfortable long | 59–74% | RPE 2–4; conversational | Pace is a broad ceiling/range; do not force the faster end. |
| Controlled steady/moderate | 75–82% | RPE 4–5; controlled | Progressive finishes and hotspot sections below threshold. |
| Threshold / cruise intervals | 83–88% | RPE 6–7; controlled and sustainable | Continuous tempo or longer intervals. The lower end is preferred initially. |
| Faster aerobic intervals | 97–100% | RPE 8; hard but not all-out | Work bouts generally lasting about 1–5 minutes with explicit recovery. Use conservatively because validation in recreational runners is limited. |
| Short controlled repetitions | Current-model equivalent mile pace, not a percentage above a measured VO2max | RPE 8–9 with full recovery; relaxed form | Optional short segments. No maximal sprinting or fast-repetition category in v1. |

The bands are Daniels-style coaching ranges, not individually measured physiological
zones. The 75–82% steady/moderate band is this repository's conservative subset of
the conventional marathon-intensity range, renamed because the first policy is for
general improvement rather than marathon preparation. The model does not authorize
a workout or determine its dose; the template policy, baseline, recovery and combined
week still do that. Do not present an exact pace to the second: round to a practical
range, retain RPE, and prefer the easier end for an estimate rather than an actual
benchmark.

This implementation is named and versioned as the repository's
`benchmark-pace-daniels-gilbert-v1` policy. It does not claim exact equivalence
with the current commercial V.O2 calculator, which has made later adjustments,
including changes for lower performance-index values. Formula tests should use
published equations and frozen examples rather than scraping or calling that site.

One race result does not directly measure every physiological threshold, and race
equivalence weakens when an athlete has different speed and endurance strengths.
If two or more reliable performances become available later, a critical-speed
policy can be evaluated as a separate version rather than silently changing this
one. Stage 2 added the typed fields and policy reference; Stage 3 now uses those
bands for planned segments only when the saved benchmark is current.

## Detailed four-week outlook and continuity

All weeks show complete proposed prescriptions. The status remains explicit:

- **Week 1 — detailed/actionable:** feeds a weekly proposal and still requires
  acceptance through the existing workflow.
- **Weeks 2–4 — detailed/provisional:** visible for review but not accepted calendar
  workouts. Their details express the current trajectory, not a promise that they
  will remain appropriate.

When the horizon rolls, retain surviving future workouts by identity and intention.
Change one only for a recorded reason, such as completed/changed/skipped feedback,
recovery, a new benchmark, a goal or target change, a new commitment, a conflict,
or an intentional trajectory decision. Do not regenerate all future workouts merely
because a new week began.

## Implemented boundary

Stage 2 implements this representation:

- Typed running-trajectory dimensions and actions
- Ordered run segments and intensity prescriptions
- Primary role plus segment-level exposure
- Template and evidence/policy references
- Conditions, reasons, unknowns and prior-intention references
- Detailed-but-provisional future week semantics

Stage 3 initially applied a held-volume policy. The approved follow-up now applies:

- Persisted immutable outlook revisions with frozen source state
- Four detailed weeks using exact/Auto run counts and a persistent staged volume basis
- Time/RPE fallback when distance or a current benchmark is unavailable
- 10% first stable builds and up to 12% later stable builds, with 20% scheduled
  recovery reductions (up to 30% in adverse recovery context), practical 0.5 km
  rounding and 25–35% quality / 35–45% long-run dose-shape bounds for generated
  three-run weeks
- Alternating tempo/interval families with practical distance templates, purposeful
  long-run variants, timed walking recoveries and reduced quality in scheduled
  recovery weeks, plus session-specific benchmark pace ranges
- Exact Week 1 revision/intention links in weekly planner snapshot v4
- Python-owned Week 1 run prescriptions that the model cannot rewrite

The deterministic follow-up does not add a model call, automatically accept workouts,
or advance pace because time passed. Its bounded volume changes are explicit
plan-to-plan coaching heuristics; feedback-driven baseline recalibration remains
Stage 4.

## Approval record

The user approved this strategy on 2026-10-04 with the understanding that the policy
can be revised after practical review, and subsequently authorized the Stage 3
implementation. On 2026-10-05 the user approved the staged distance policy, practical
rounding, pace-first display and purposeful tempo/interval alternation documented
above. No paid model call was authorized or used.

Current implementation verification: the full Python suite passed 819 tests. The
disposable PostgreSQL check was attempted but could not connect because the local
PostgreSQL service was unavailable. No application-record write or paid model call
was made.
