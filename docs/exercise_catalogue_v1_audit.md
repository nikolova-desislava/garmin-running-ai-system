# Exercise catalogue and workout readiness audit

Reviewed 2026-10-20. Audit only: no catalogue, prompt, workout policy or application
record changed. Existing staged and unstaged work was preserved.

Implementation follow-up: the owner subsequently approved this plan. See
[the implemented metadata and composition changes](exercise_catalogue.md).
The findings below preserve the pre-change audit rather than describing the
current catalogue.

## Conclusion

Keep the existing workout architecture. Before v1, finish explicit exercise
metadata and a bounded composition/dose correction pass. The strongest concrete
workout issue is a generated second plyometric exercise without a dose rule,
with both jumps listed after the main lifts. Repeated movement patterns also
deserve review, but overlap alone does not establish a bad workout.

This is an engineering and prescription-coherence audit, not an independent
coaching assessment or evidence that these workouts produce physiological gains.

## Catalogue coverage

Inspected all **34 entries** in `knowledge/workout_library/exercise_catalog.yaml`
and their runtime definitions from `build_exercise_catalog`.

- 34 unique IDs. All entries have patterns, goals, equipment, fatigue cost and
  intended session families. Every referenced movement pattern is defined.
- **0/34 have explicit `muscles` values.** All runtime muscle tags are inherited
  from the union of movement-pattern defaults.
- No primary/secondary/stabilizer distinction or per-entry anatomy source.
- `ankle`, `hip`, `knee`, `grip` and `trunk` mix regions/functions with muscle labels.
- The assistant gets these tags only for normalized exact ID/name matches.
  Unknown names get empty tags, rather than a guessed match.

The table records every entry. “Broad” means adequate for a coarse explanation,
not a validated muscle-dose model. Suggested distinctions require sourced
metadata review before implementation. No muscle contribution percentages or
automatic set-equivalence weights are proposed.

| Exercise ID | Current inherited muscle tags | Audit finding / metadata action |
| --- | --- | --- |
| romanian_deadlift | hamstrings, glute_max, back | Broad. Distinguish target muscles from back stabilization. |
| single_leg_romanian_deadlift | hamstrings, glute_max, back, quadriceps, glute_medius | The single-leg category adds the same tags as a lunge. Distinguish hinge work from balance/stabilization. |
| hip_thrust | glute_max, hamstrings | Broad. Make the intended glute emphasis explicit without equal-muscle-dose claims. |
| glute_bridge | glute_max, hamstrings | Broad. Preserve its own entry and variant/setup limitations. |
| bulgarian_split_squat | quadriceps, glute_max, glute_medius | Broad. Separate primary action from stabilization and technique-dependent emphasis. |
| reverse_lunge | quadriceps, glute_max, glute_medius | Broad. Do not treat a new exercise name as a new movement stimulus. |
| step_up | quadriceps, glute_max, glute_medius | Broad. Box height and execution are not represented by these tags. |
| goblet_squat | quadriceps, glute_max | Broad. Explicit tags can support the tired-quads explanation. |
| cable_abduction | glute_medius, glute_max | Separate abduction from extension. Entry combines cable, band and machine variants. |
| glute_biased_back_extension | hamstrings, glute_max, back | Tags alone cannot establish the intended glute bias. Add a technique-dependent qualification. |
| cable_kickback | glute_medius, glute_max, hamstrings | Union of isolation/extension categories obscures the distinction from abduction. |
| push_up | chest, triceps | Broad. Review shoulder and trunk support without treating all involvement as direct stimulus. |
| row | back, biceps | Generic variation. Distinguish horizontal pulling from the two vertical-pull entries. |
| lat_pulldown | back, biceps | Broad. Explicit vertical-pull role would improve overlap explanations. |
| pull_up | back, biceps | Same tags as pulldown. Assisted/unassisted variants need an honest shared description. |
| chest_press | chest, triceps | Broad. Equipment variants should not imply identical execution or demand. |
| overhead_press | chest, triceps, shoulders | Inherits chest from every upper push. Give shoulder pressing its own target description. |
| lateral_raise | shoulders | Broad but nonspecific. Distinguish the isolation role from overhead pressing. |
| farmer_carry | grip, trunk | Functional labels, not muscle names. Keep carry/support demands separate from direct muscle targets. |
| sled_push_pull | quadriceps, glute_max, trunk | One entry covers two movements. Avoid pretending it has one precise target profile. |
| wall_balls | quadriceps, glute_max, trunk, chest, triceps | Generic upper-push inheritance does not describe the overhead component well. |
| walking_lunge | quadriceps, glute_max, glute_medius, trunk | Broad. Review overlap with reverse lunges in the same session. |
| burpee_broad_jump | quadriceps, glute_max, trunk, calves | The component movement/variant matters. Generic station+jump tags omit upper-body differences. |
| ski_erg | back, shoulders, trunk | Shares exactly the rowing tags. Needs its own movement and muscle description. |
| row_erg | back, shoulders, trunk | Omits the leg drive from the tag list. Needs its own description. |
| box_jump | calves, quadriceps, glute_max | Broad. A power/technical role is different from hypertrophy set accounting. |
| explosive_lunge | calves, quadriceps, glute_max, glute_medius | Broad. Preserve jump/landing and unilateral roles separately. |
| pogo_hop | calves, quadriceps, glute_max | Same tags as box jump. Needs its own emphasis and a supported dose when selected. |
| calf_raise | calves, ankle, hip, knee | Region labels inherited from all prehab. Replace with exercise-specific muscle information. |
| tibialis_raise | calves, ankle, hip, knee | Identical to calf raise, with no tibialis label. Clear loss of exercise-specific information. |
| controlled_step_down | calves, ankle, hip, knee, quadriceps, glute_max, glute_medius | Too broad to explain knee-dominant work versus stabilization. |
| banded_lateral_walk | calves, ankle, hip, knee, glute_medius, glute_max | Prehab inheritance adds unrelated regional labels. Separate hip-control role from direct targets. |
| dead_bug | trunk | Too coarse to distinguish anti-extension from other core roles. Existing goal tags help. |
| side_plank | trunk | Identical muscle tag to dead bug. Existing lateral-trunk goal should remain explicit. |

### External spot checks

These sources support particular distinctions, not the whole table or workout
effectiveness:

- [Concept2 rowing anatomy](https://www.concept2.com/training/articles/rowing-muscles-used)
  describes coordinated leg, trunk and arm involvement. The current row-erg tags
  omit that leg involvement.
- [Concept2 skiing anatomy](https://www.concept2.com/training/articles/skiing-muscles-used)
  describes the skiing action separately. Identical row/ski labels lose that
  exercise-specific information.
- ACE's [calf-raise entry](https://www.acefitness.org/resources/everyone/exercise-library/73/standing-calf-raises-wall/)
  and [shoulder-press entry](https://www.acefitness.org/resources/everyone/exercise-library/186/seated-shoulder-press/)
  provide exercise-specific body-part and execution descriptions.

This is not a completed source-by-source anatomical validation of all 34 entries.

### Names outside the typed catalogue

The broader strength library also mentions examples without their own exact
catalogue entries: single-leg balance, short-foot drills, Pallof press, suitcase
carry, plank, leg press, cable pull-through and additional jumping/landing drills.
Some other names are possible aliases or broad patterns, not distinct exercises.

This does not mean the deterministic builder selects all these examples. It uses
the typed catalogue. It does mean free-text/manual/legacy prescriptions cannot be
assumed to have complete tags. Do not fuzzy-match different exercises or expand
the supported catalogue merely to eliminate all unknown labels.

## Actual generated workout inspection

Built two synthetic four-week hybrid outlooks using `_state()` and `_weeks()`
from `tests/test_hybrid_outlook.py`, with two and three Strength/HYROX days.
The fixture has a HYROX goal and some plyometric experience. No running trajectory
was supplied, so these examples **do not assess running/gym spacing**.

Twenty session instances were inspected. The two outlooks share eight sessions,
so they are not twenty independent quality trials. Full local outputs:

`artifacts/evaluations/2026-10-20_catalogue_audit_nypayr5q/`

| Example | Observed output | Interpretation / proposed action |
| --- | --- | --- |
| Oct 9 lower strength | RDL, goblet squat, hip thrust, controlled step-down, calf raise | Recognizable hinge/squat/extension/support structure, with quantities and rest. Keep as a baseline example. |
| Oct 12 HYROX | Sled, walking lunge, reverse lunge, push-up, dead bug | Station rotation adds walking lunges while retaining a reverse-lunge strength slot. Review whether both have a stated purpose. Different IDs do not guarantee useful variation. |
| Oct 14 lower strength | RDL, Bulgarian split squat, hip thrust, box jump, pogo hop | Both jumps follow the lifts in the dose block. Box jump consumes the sole `plyometric_primer` dose-rule match. Pogo hop has unknown classification and no prescribed quantities. This conflicts with the existing “primer while fresh” library guidance and leaves an incomplete exercise. Fix before release. |
| Oct 21 lower strength | RDL, goblet squat, glute-biased back extension, controlled step-down, calf raise | Two hinge-related entries can be intentional, but rotation should preserve a clear secondary purpose rather than imply automatic improvement. |
| Oct 11 upper strength | Row, push-up, overhead press, dead bug, lat pulldown, pull-up | Three pulling exercises, including two vertical pulls, arise from slot filling. Review duplication against the session purpose rather than adding exercises merely to satisfy counts. |

The jump ordering persists through `_hybrid_exercises`, which iterates dose
blocks/items without reordering. The missing dose is already surfaced as an
advisory by the dose engine. The composer and dose rules need to agree about what
can be selected and fully prescribed.

These examples do not show that all workouts are poor. They do show why passing
structural tests is insufficient to declare workout quality finished.

## Bounded v1 follow-up

1. **Metadata:** source and explicitly describe all 34 supported entries, using
   the existing catalogue. Keep anatomy, movement role and general demand
   distinct. Add reviewed aliases only where identity is unambiguous.
2. **Concrete workout defects:** align selected exercises with supported dose
   rules and place primers consistently with existing guidance. Do not invent a
   dose for an unsupported second jump.
3. **Composition review:** propose narrow fixes for duplicate lunge/vertical-pull
   selections and unclear rotation. Preserve exercise counts, progression,
   quantities and existing rules unless a specific change is reviewed.
4. **Acceptance:** inspect a normal week, a crowded week with actual running
   intentions and commitments, and a fatigue-adjustment case. Require executable
   prescriptions, explainable roles and truthful adjustment limits.
5. **Freeze:** defer muscle-specific volume optimization, automatic lifting-load
   progression and a broader exercise library. Finish the existing release gates.

The assistant's generic fatigue candidate remains a separate limitation. Metadata
improvements alone will not make it selectively reduce quadriceps work.

## Verification

Passed the existing focused checks:

```bash
.venv/bin/pytest -q tests/test_workout_architecture.py tests/test_workout_library_contracts.py tests/test_workout_composer.py tests/test_workout_dose_policy.py tests/test_hybrid_outlook.py
```

Also checked unique catalogue IDs, required descriptive fields and defined
movement-pattern references, and generated the synthetic outlooks above.
No paid model calls, personal database access, browser run, full-suite run,
workout edits, commit or publication.
