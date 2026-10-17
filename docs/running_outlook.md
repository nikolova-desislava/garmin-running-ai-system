# Four-week running outlook

Initial implementation: 2026-10-04; latest approved allocation revision: 2026-10-12.
See [approved policy](running_policy_revision_proposal.md) and
[research with transfer limits](running_policy_research_2026_10.md). The UI and
workflow descriptions below describe the original outlook integration; the guided
Plan workflow also uses the same builder.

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
- The saved recent self-reported mileage is the full first-week distance basis,
  subject to feasible session sizes. Missing optional inputs and demanding future
  commitments do not apply a blanket 70% multiplier.
- A confirmed baseline supports one cycle: establish, approximately +6%, +10%,
  then recovery at 10% below the peak. For an 18 km baseline this produces
  18 → 19 → 21 → 19 km. Half-kilometre rounding can allow up to 15%
  growth. Subsequent cycles hold the peak until the dated baseline is updated in
  Profile; prescriptions and completion ticks do not prove actual mileage.
- A fresh guided plan anchors its opening full week to the currently saved baseline;
  it does not silently inherit the middle of an older preview's cycle. A persisted
  rolling-outlook refresh still preserves overlapping intention lineage.
- New guided plans start on Monday and use four complete weeks. The lower-level
  projection retains conservative partial-week behavior only for existing records
  and compatibility: completed roles are retained, unknown actual mileage stays
  unknown, and missed distance is never treated as catch-up debt.
- A current dated benchmark may provide versioned pace ranges. Pace always remains
  paired with RPE and gives way to conditions or unusual fatigue. Stale or absent
  benchmarks produce no pace target.
- Fixed calendar quantities remain authoritative. Accepted workouts retain their
  existing prescription and lineage. The outlook links them as commitments without
  creating a second weekly workout.
- Completion without an explicitly recorded quantity proves only activity and date.
  It never supplies distance, pace, sets, working load or HYROX running distance.
- Recent poor-recovery declarations hold volume and suppress quality within their
  dated window. Demanding commitments influence spacing without removing
  the week's purposeful running stimulus or changing its mileage, and without proving
  poor recovery or automatically cutting easy mileage. Active limitations remain
  explicit constraints; none of these is a measured readiness score.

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

Long runs remain predominantly easy. One progressive or hotspot variant is targeted
per reviewed four-week cycle, with a second when the declared weekly load remains
moderate enough. The two variants alternate order between cycles. They retain the
same long-run distance and do not reduce the separate quality prescription. HYROX
and lower-body work may remain in the same week; the shared scheduler penalizes
adjacent demanding lower-body sessions. Recovery weeks, missing recent long-run
context and fixed long runs whose internal structure is unspecified remain comfortable.

Run frequency determines soft allocation preferences: one capped, predominantly
aerobic/endurance session based on recent single-run experience (easy during recovery
or when baseline evidence is insufficient), accompanied by a recommendation to use at
least two runs when running improvement matters; two quality plus longer easy; three easy/quality/long
around 30/30/40; four with two easy runs, quality around 22.5% and long around
32.5%; additional days add easy running. Quality work and complete quality-session
distance are different quantities. Fixed values, practical structures and the
recent single-session review boundary take priority over share targets. Unknown
mileage uses time; explicit zero is a separate short easy starting context.

Weekly schedules are selected as one continuous four-week combination. The ordinary
consecutive-day scoring continues across Sunday-to-Monday boundaries, so an avoidable
long-run-to-quality or long-run-to-lower-body pairing is penalized even though the
workouts appear in different calendar weeks.
When four or more weekly sessions make one close pairing unavoidable, the same demand
scores choose the lower-cost boundary. This remains a planning heuristic rather than a
physiological recovery guarantee.

Quality pace formulas remain benchmark-derived and session-specific. Broken tempo
repetitions use the faster side of the threshold-derived band; true 400–1000 m
intervals use the faster aerobic band. Progressive and hotspot sections use a
controlled 80–86% modeled-demand band. These exact ranges are application policy,
not measured physiological zones. The saved benchmark is not automatically improved
as the calendar advances.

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

## Verification of the 2026-10-12 allocation revision (completed 2026-10-13)

Synthetic checks cover frequency 0–7, baseline/actual unknowns, fixed quantities,
individual-session limits, bridge weeks, bounded progression, recovery, hybrid
conditioning, exact evidence references and acceptance.

- Final running-policy, outlook, trajectory, hybrid and evidence checks: **92 passed**; no model calls.
- Disposable PostgreSQL: **413 passed** in the broader workflow/migration run,
  then **64 passed** in the final policy-only run (overlapping coverage). Both
  databases were removed; application records were not changed.
- Offline retrieval evaluation: hybrid retrieval passed support classification and
  annotated relevance@5 on all **30 cases**. Lexical and character baselines retain
  some misses. This evaluates retrieval, not generated answer quality; the 15 human
  review cases remain unscored. Local output: `/tmp/runsage-running-policy-evaluation-20261012`.
- Full Python run: **969 passed**, with three new fixture failures in the copy
  collected before their correction. All three corrected cases passed in the final
  92-case run, which also covers the added constrained-peak recovery regression.
  No failures remain outstanding; the full suite was not repeated after these
  focused corrections.

Two older assistant-acceptance fixtures now freeze their synthetic clock instead
of depending on the machine date. Three new commitment tests were corrected to
request a nonzero strength target, preserving the production contradiction check.
No migration, paid call, live-data write, commit or push was performed. These
checks establish implementation behaviour, not physiological effectiveness.
