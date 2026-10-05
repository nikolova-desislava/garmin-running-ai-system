# Four-week running outlook

Initial implementation: 2026-10-04; approved running-policy refinement: 2026-10-05.

The Training page now contains a **Four-week running outlook** above the weekly
calendar. Select the Monday that should become Week 1 and choose **Create outlook
from selected week**. The result shows concrete dates, distances or times, ordered
segments, recoveries, RPE and supported pace ranges for all four weeks.

Week 1 is actionable. Weeks 2–4 are equally detailed but provisional: they explain
the current direction and will be reconsidered as the horizon rolls. Creating an
outlook saves no accepted workout and makes no model call. **Generate week proposal**
copies the Week 1 running intentions unchanged and uses the existing planner for the
remaining strength, HYROX, dance and recovery demand. The ordinary draft review and
acceptance flow still controls what reaches the calendar.

## Inputs and decisions

The builder reads the existing saved profile, structured goals through the athlete
state, explicit weekly targets, factual outcomes, direct calendar completions,
recovery check-ins and future calendar/accepted commitments. It uses a single factual
cutoff and stores the full source-qualified state with the outlook revision.

- Numeric run-day targets remain exact. Auto falls back to the saved recent run
  frequency. Creation stops if neither value is known.
- The saved self-reported four-week average is the initial weekly distance basis.
  The trajectory then uses persistent establish, build, recovery and return stages.
  The first stable build adds 10% to the prior planned peak and later stable builds
  may add up to 12%; a scheduled recovery removes 20%, while adverse recovery
  context can remove up to 30%, and every weekly target is rounded to 0.5 km.
  Without explicit actual distance, the plan is capped at 20% above the saved
  baseline until that baseline is updated. These are transparent coaching
  heuristics, not inferred physiological adaptation.
- A current dated benchmark may provide versioned pace ranges. Pace always remains
  paired with RPE and gives way to conditions or unusual fatigue. Stale or absent
  benchmarks produce no pace target.
- Fixed calendar quantities remain authoritative. Accepted workouts retain their
  existing prescription and lineage. The outlook links them as commitments without
  creating a second weekly workout.
- Completion without an explicitly recorded quantity proves only activity and date.
  It never supplies distance, pace, sets, working load or HYROX running distance.
- Recovery declarations, active limitations and demanding commitments make planned
  structures more conservative. They are contextual scheduling facts, not a computed
  physiological readiness score.

Quality sessions alternate between tempo below the benchmark-estimated threshold
region and controlled intervals above it. Each family has its own progression:
3 × 1 km tempo can progress to 2 × 2 km when tempo returns, while the 400 m
interval family can scale its repetition count before progressing to 5 × 800 m.
Scheduled recovery weeks retain a
smaller reduced quality session; adverse recovery context can replace it with easy
running. The catalogue also contains a continuous tempo and a
200–400–800–400–200 m ladder for later turns in the sequence. Quality sessions use
100 m work units, a 1–2 km warm-up, an exactly 1 km cool-down and timed walking
recoveries (45 seconds for 200 m, 60 for 400 m, 90 for 800 m and 120 for kilometre-
plus work). Walking recovery is never counted as running distance. Generated
easy/long totals use whole or half kilometres.

For interval sessions, the distance split is direct: warm-up, work repetitions,
walking recovery and the 1 km cooldown. The builder does not insert an easy running
extension between warm-up and work; the repetition count absorbs the required quality
dose while keeping the warm-up short. Tempo pace ranges are also tightened toward the
faster end of the supported benchmark band, while remaining slower than interval pace.

Long runs rotate purposefully between comfortable, progressive-finish and controlled-
middle hotspot variants when the week can absorb the moderate exposure. The faster
section remains inside the long-run total and is tracked as segment-level intensity;
it is not added again as a separate quality session.

For a normal three-run week, the generated quality session is kept between 25% and
35% of total running distance, the long run between 35% and 45%, and the easy run
receives the remaining distance. These are dose-shape bounds for the generated
week; an explicitly fixed calendar quantity remains authoritative and can require
review. Quality pace ranges are session-specific: tempo ranges become slightly
faster as the tempo family progresses, while interval pace is deliberately faster
than the previous conservative band and still reflects repetition length and
progression. They remain close to the frozen benchmark bands and never
pretend that time alone improved capability.

The pace column is primary in the outlook. RPE remains a secondary conditions check.
“Threshold” is explicitly an estimate derived from the saved benchmark; it is not a
measured blood-lactate threshold. Without a current benchmark, the UI says that pace
is unavailable instead of presenting RPE as an equivalent pace prescription.

## Persistence and stale-input handling

`training_outlook_revisions` stores immutable JSON content with an outlook identity,
revision and parent IDs, horizon dates, factual cutoff and input fingerprint. Only one
revision is current in this single-user application. An unchanged refresh returns the
same revision; changed inputs or a rolled horizon preserve the old row and create a
new current revision.

Weekly planner snapshot v4 stores the exact outlook revision and actionable intention
IDs. Plan metadata also maps each intention ID to the persisted planned-session ID,
preserving the link through draft acceptance and serialization without another table
column. If profile, targets, commitments, completions or feedback change after outlook
creation, weekly generation asks for an outlook refresh instead of silently using
stale prescriptions.

## Current boundary

The active policy now provides bounded plan-to-plan distance progression and practical
running templates. It does not infer fitness or faster paces as weeks pass, learn an
uncapped baseline from completion status, revise the outlook with an LLM, import
Garmin activities, or create detailed strength/HYROX trajectories. Feedback-driven
recalibration and goal-specific quality ratios remain subsequent work described in
[the approved rolling-outlook plan](training_outlook_plan.md).

Verification on 2026-10-05: the focused running-outlook and trajectory regressions
passed, and the full Python suite passed 819 tests. The disposable PostgreSQL check
was attempted but could not connect because the local PostgreSQL service was
unavailable. No application records or paid model calls were used.
