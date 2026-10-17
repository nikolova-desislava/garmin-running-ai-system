# Running policy revision — approved implementation

Approved and implemented: 2026-10-12. The user approved the proposal after reviewing
the evidence boundaries. Numerical choices below remain application heuristics.
[Source notes and links](running_policy_research_2026_10.md) define R/C source IDs.
This document supersedes the older running allocation rules in `running_outlook.md`.
It does not replace the shared architecture or authorize unrelated strength changes.

## Recommendation

Keep the existing deterministic planner, detailed outlook, benchmark pace system,
workout families, saved profile and acceptance lifecycle. Correct allocation and
progression interactions. Use a Runna-like progression experience with explicit
application heuristics, not a claim to reproduce Runna or a scientifically proven
formula. The exploratory ML model remains outside prescription authority.

## Replaced behaviour and approved change

| Previous behaviour in running_outlook_service.py | Implemented change |
| --- | --- |
| `_roles`: one easy; two easy/long; three easy/quality/long; additional easy runs | Select roles using frequency, established running context and competing demands; two runs need not always exclude quality |
| `_amounts` applies long 35–45% across frequencies | Frequency-specific soft allocation targets; recent session size and feasible workout structure take priority |
| `_baseline_distance` proportionally scales volume down when frequency falls | Assess per-session feasibility rather than automatically scaling or squeezing all mileage into fewer runs |
| `_week_distance` and `adverse_recovery` apply 70% of baseline, including for demanding commitments | Remove commitment-triggered blanket reduction; handle schedule demand and reported poor recovery separately |
| Planned build ceiling stays at 120% of original baseline | Replace indefinite ceiling with bounded reviewed cycles and simple user baseline reconfirmation |
| Long-run share minimum can override the preceding longest-run review cap | Make precedence explicit; share targets cannot defeat individual-session review |
| Long-run variants rotate by calendar offset | Make harder long runs compete with other quality exposure instead of stacking automatically |
| Any completed run makes remaining-week mileage unknown/time based | Use explicit actuals when available; otherwise preserve sensible remaining prescriptions and label the full-week actual total unknown |

The previous 70% branch was not directly triggered by missing mileage. Its triggers
included low recovery, active limitations, recent weak feedback and demanding
commitments. Missing data and adverse observations must remain distinct.

## 1. Starting point and progress

- Start a complete first week near the saved recent weekly mileage when the
  requested frequency and recent single-run experience can accommodate it.
  Do not reduce it just because imports, pace, or recovery answers are absent.
- Preserve a reported three-week baseline as self-report. Explicit actuals may
  supplement it but are not required; accepting or completing a prescription
  does not establish its actual distance.
- Zero mileage is a beginner/return context, not missing data. Percentage growth
  from zero is undefined as a useful prescription. Unknown distance uses a
  disclosed time-based starting point or one targeted clarification.
- Keep establish → build → build → recovery for the opening cycle. Later cycles
  use return → build → build → recovery. A persisted rolling-outlook refresh keeps
  its progression anchor; a newly reviewed guided plan starts from its current saved
  baseline. This is a coaching/product choice, not a biological law.
- Established-runner build target: approximately **6% then 10%**, with
  practical rounding permitting an increase up to **15%**, only when the full
  allocation is feasible. Slower growth or holding volume remains valid. Do not
  use 15% as a minimum or compound it indefinitely. R01 does not validate these values.
- Example of a feasible *weekly-total target*, not a completed personal plan:
  **18 → 19 → 21 → 19 km**. Builds are 5.6% and 10.5%; recovery is 9.5% below
  the latest peak. These totals remain conditional on session-size and scheduling checks.
- Default planned recovery: approximately **10% below the latest peak**. Reduce
  demanding work preferentially; retain the chosen
  run count where feasible. Preserve a small quality exposure only if appropriate.
  No need for an automatic 50% cut. Pain/illness handling is separate and cannot
  be constrained to this ordinary deload range.
- After recovery, return toward the previous supported peak rather than adding
  10% to the reduced week or treating the return percentage as novel overload.
  At the next cycle review, ask for a simple updated mileage/longest-run confirmation
  where needed; do not demand activity-by-activity logging or silently raise capability.

Support: R01/R02 constrain claims about injury prevention; C01/C02 inform coaching
structure. Exact rates, rounding allowance and recovery percentages are reviewed heuristics.
The implemented ordinary recovery reduction is 10% of the known composed peak
available in the outlook (rather than an unattainable requested target).

## 2. Run-frequency allocation

Percentages below are starting preferences, **not hard physiological limits**.
They apply to full session running distance, including warm-up and cooldown.
The current 25–35% quality / 35–45% long limits would become three-run preferences,
not requirements applied to every frequency. This change has user approval.

| Runs/week | Approved default | Allocation logic |
| --- | --- | --- |
| 0 | No generated standalone runs | Explicit zero wins over a running goal or Auto fallback. Do not add hidden running to HYROX; clarify a no-running restriction versus zero standalone runs if relevant. Preserve explicit existing commitments and surface conflicts. |
| 1 | One mainly easy, manageable run | Base it on recent single-run experience, not the entire former weekly total. No routine full quality workout or separate long-run quota. Experienced users can retain a modest familiar stimulus when appropriate. Do not promise maintenance of all fitness. |
| 2 | One shorter easy or controlled quality session + one longer easy run | For established runners tolerating quality, alternate a modest tempo/interval family in the shorter session. Beginners, returners or heavily loaded weeks can use easy/easy. Start near 45/55 when feasible; never impose a 40% long-run ceiling. |
| 3 | Easy + one quality + long | Retain roughly 30/30/40 as a preference, with quality structure and recent longest run checked before distributing the remainder. |
| 4 | Two easy + one quality + long | Initial preference: quality about 20–25%, long about 30–35%, easy runs share the remainder. Adding a day redistributes existing mileage first; it does not automatically add a second hard day. Preserve a sensible established long run even if its share differs. |
| 5–7 | Additional easy running by default | Select session sizes from history and availability, not one universal percentage table. A second quality session needs a separate goal/load justification; frequency alone is insufficient. |

These defaults synthesize practical constraints and C01–C06; no cited trial tests
this exact table. R03/R04 argue against treating one intensity split as mandatory.

For example, at 18 km a three-run allocation could be 6 km easy + 5 km quality
(including preparation/recovery running) + 7 km long, if those session sizes fit
the baseline. A four-run allocation could be 3.5 + 4 km easy, 4.5 km quality and
6 km long. These illustrate arithmetic only; they are not instructions to shorten
an established long run or force a quality template into an inadequate distance.

## 3. Session-size checks outrank percentage targets

- Review **every** run against recent session experience, including an interval
  session whose warm-up makes it the week's longest. A long run should be at
  least as long as ordinary easy runs; ties are acceptable. Do not inflate the
  long run solely to satisfy its label if the weekly target is infeasible.
- R02 supports attention to growth relative to the recent longest run. Keep an
  approximately 10% single-session increase as a **review trigger**, not an injury
  guarantee. Use recorded actual distance or a dated explicit self-report. With
  only a reported four-week longest run, record that approximation and uncertainty.
- Generated candidates should normally remain within that review boundary.
  If it prevents the requested weekly total, first redistribute to shorter runs;
  otherwise show the achievable total and reason. Do not let share minima override it.
- Do not automatically ratchet the cap after each newly planned run. Future
  weeks may show conditional progression based on assumed preceding training,
  clearly separated from observed history and rechecked before execution/replanning.
- One or two runs cannot necessarily absorb a weekly total formerly spread over
  four runs. Likewise, adding frequency should spread current volume before
  growing volume and quality together. Unknown recent frequency must not silently
  invoke a proportional reduction; ask only when it changes feasibility.
- Retain 0.5 km easy/long increments and 100 m work repetitions. Build the complete
  workout before checking totals. Never pad an interval session with an unwanted
  easy block or excessive warm-up merely to hit a share. Reallocate differences
  to suitable easy sessions, or disclose a small total deviation.

## 4. Quality, variety and long runs

- Retain purposeful tempo/interval alternation. Variation should preserve a
  comparable intended stimulus so progression is legible; a new shape every week
  is not itself an adaptation mechanism. Repeating a useful family later is valid.
- Define quality by **work-segment duration/intensity**, not the entire quality
  session's distance. Warm-up/cooldown are easy running. Walking recovery has
  duration but contributes no prescribed running distance. Estimated time from
  prescribed pace remains an estimate, not measured physiological zone time.
- Keep most planned running time easy as an application preference. Do not impose
  exact 80/20 or call 30% quality-session mileage 30% high-intensity exposure.
- Keep the requested 1–2 km warm-up → work → exactly 1 km cooldown and timed
  walking recoveries for established distance templates. These are user/template
  choices, not scientifically unique optimal values. Very short/beginner sessions
  need a different simple template rather than distorted distances.
- Keep benchmark-derived, session-specific paces; progress work quantity/structure
  before assuming faster fitness. Tempo is controlled, approximately near/below
  the estimated threshold; benchmark calculations do not measure lactate threshold.
  Update pace capability through new evidence or explicit review, not the week number.
- Long runs remain predominantly easy. Offer **one or two** progressive-finish or
  controlled-middle variants per four-week cycle when the declared weekly load and
  spacing fit. Preserve the weekly total, long-run distance and separate quality
  prescription; use the shared schedule to avoid adjacent demanding lower-body
  sessions where possible. This frequency is an approved application heuristic.

Research: R03–R05 support the families and uncertainty; C03/C04 illustrate
purposeful variety. They do not validate our exact rotation or one-variant quota.

## 5. Hybrid demands, feedback and incomplete weeks

Ordinary strength training and future commitments do not prove poor recovery.
Use demand tags to arrange the week and identify competing work. Prefer separation
of demanding leg sessions when practical; no universal 48-hour biological rule is
claimed. Hard HYROX conditioning can justify less running quality without
automatically cutting easy mileage by 30%. Station technique and upper-body
strength need not have the same consequence. Do not convert HYROX into invented
running kilometres or equate its demands to a measured run. R07 supports considering
concurrent training, not a calibrated fatigue score.

An explicit poor-recovery report should first prompt a bounded session/week
adjustment or hold, with the affected date window visible. Do not propagate one
old low-feeling observation into every future week. Pain, injury and illness need
separate handling; they are not ordinary fatigue or evidence that a deload makes
continued training appropriate. This proposal is not a rehabilitation policy.

For a partial week, preserve completed history and existing remaining session
roles. Do not rerun the two-run role table merely because one of three runs is
already completed. If actual completed distance is known, reconcile it once using
lineage/links. If unknown, retain it as unknown and avoid assigning the full weekly
distance to remaining days. Existing future distance prescriptions need not all
become time-only. A newly started partial week is a bridge to the first full week,
not a reason to cram the whole baseline into fewer days. Missed runs are not debt.

## 6. Implementation and validation

1. Extract the small allocation/progression calculations from the existing builder;
   reuse current snapshot, pace, workout structure and lifecycle contracts.
2. Correct the 70% trigger, frequency-specific roles and allocation, precedence,
   partial-week handling, cycle review and total reconciliation.
3. Add a compact decision record: source baseline, planned target, selected roles,
   rounding, constraints, actual result and reasons for deviation. Keep scientific
   principle, coach convention, user preference and calculation distinct.
4. Evaluate synthetic full plans, then connect approved decisions and reviewed
   source claims to assistant explanations. No LLM is required to calculate doses.

Required scenario coverage before accepting the policy:

- Zero versus Auto; baseline zero versus unknown; 1/2/3/4/5–7 runs.
- Frequency changes with unchanged mileage and with unknown prior frequency.
- 18 km stable three-run week, low-volume four-run week, and very high-volume input.
- Recent longest run too short for the desired share; missing or stale longest run.
- Long run at least as long as ordinary easy runs, with no forced long-run inflation.
- Valid quality structure, 100 m work units, 0.5 km easy/long units and accurate totals.
- Rounding at very low mileage: hold/time-based option instead of a forced large jump.
- Hard HYROX versus technique/upper-body work; old versus current recovery observations.
- Fixed work exceeding counts/volume; fixed values preserved with a visible conflict.
- Completed quality session plus two remaining runs; unknown actual distance;
  explicit linked outcome counted once; midweek start and no past backfilling.
- Deload/return across rolling windows, interruption, no catch-up mileage and no
  automatic pace gains. Unknown feedback is neither poor recovery nor verified tolerance.

Implemented in `running_policy.py` (pure calculations) and the existing outlook
builder. `OutlookBuildInput.actionable_from` carries the selected start date;
a partial opening week anchors progression at the following first full week.
`hybrid_outlook.plans_conditioning` shares the existing conditioning-phase choice
with running allocation, including when the horizon rolls. Exercise recipes and
pace formulas remain unchanged.

The dated mileage baseline supports one two-step build cycle. Later previews hold
that peak (with scheduled recovery) and explain that Profile mileage/longest-run
confirmation is needed for further growth; there is no new confirmation form.
Future session limits are conditional projections from recent longest-run experience,
not newly observed records. Unknown/stale longest distance is disclosed without
silently cutting reported weekly mileage.

Completed roles reserve their place in the full week; explicit actual distances
reduce remaining volume once. When recorded distance already consumes the budget,
generation asks for review of remaining run-day targets rather than silently adding
catch-up volume. At very low mileage, a slot that cannot fit a meaningful distance
becomes a disclosed short easy time prescription, making total running distance
unknown. Fixed quantities remain authoritative or return an actionable template-fit
conflict; they are never silently rewritten to satisfy a percentage.

Every volume decision records the baseline, requested target, constraints and final
composed future running distance. Timed walking recoveries do not make known running
distance unknown. These traces feed the existing assistant context. Reviewed R01/R02
source sections are available by exact reference in the versioned evidence corpus;
the proposal itself is not retrieval evidence. Research findings, observational
limits and numerical application heuristics remain distinct.

Builder fingerprints invalidate older unaccepted previews; saved accepted workouts
are unchanged. No migration, external activity import or paid model call is needed.
Generate a fresh preview to see this policy. Regression results are recorded in
[running outlook](running_outlook.md).
