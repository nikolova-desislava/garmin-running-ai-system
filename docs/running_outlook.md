# Four-week running outlook

Implemented: 2026-10-04.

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
  It is held steady; elapsed weeks do not create automatic progression. If distance
  is unknown, prescriptions use explicit minutes and RPE.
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

Purposeful template variation includes comfortable running, controlled tempo or
cruise intervals, controlled faster-aerobic intervals, and progressive or hotspot
long-run structures. The calendar-anchored rotation preserves overlapping future
workouts when an unchanged outlook rolls forward. Each selection states its purpose;
variation alone is not treated as progression.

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

The first active policy maintains the declared baseline and provides purposeful
structure. It does not yet learn progression from completed feedback, automatically
advance volume or pace, revise the outlook with an LLM, import Garmin activities, or
create detailed strength/HYROX trajectories. Those are subsequent stages described
in [the approved rolling-outlook plan](training_outlook_plan.md).
