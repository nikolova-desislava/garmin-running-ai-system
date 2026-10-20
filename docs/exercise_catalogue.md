# Exercise metadata and bounded composition — v1 finish

Implemented 2026-10-20 after the owner approved the [full audit](exercise_catalogue_v1_audit.md).

## Interpretation and sources

All 34 existing exercises now have explicit main targets, selected supporting muscles, a movement family, variant notes and source references. Main/supporting roles are descriptive product interpretations of the linked movement guidance, not measured activation rankings. Sources sometimes describe a related variant: transfers across equipment, stance, supported versus unsupported positions and jump variants remain qualified in the notes. Labels are not exhaustive anatomy and must not become hypertrophy set-equivalence weights. No diagnosis, treatment, numerical muscle stimulus or automatic muscle-specific dosing is introduced.

The catalogue keeps the existing `muscles` key for main targets, adds `supporting_muscles`, and exposes both separately to the assistant. The combined `muscle_tags` remains compatible. Old frozen exercise definitions load with empty new fields, rather than invented primary/supporting roles. Names still use exact normalized matching. No broad aliases or extra exercises were added.

| Exercise | Main targets | Supporting muscles | Interpretation | Sources |
| --- | --- | --- | --- | --- |
| Romanian deadlift | hamstrings, glute_max | spinal_erectors | Hip hinge. Back muscles help hold the trunk position. | [source 1](https://www.acefitness.org/resources/everyone/exercise-library/317/romanian-deadlift/) |
| Single-leg Romanian deadlift | hamstrings, glute_max | glute_medius, spinal_erectors | Single-leg hinge with additional balance demands. It is not a knee-dominant lunge. | [source 1](https://www.acefitness.org/resources/everyone/exercise-library/329/single-leg-romanian-deadlift/) |
| Hip thrust | glute_max | hamstrings, abdominals | Bench-supported hip extension. Setup and knee angle affect muscle contribution. | [source 1](https://www.acefitness.org/resources/everyone/exercise-library/367/elevated-glute-bridge/) |
| Glute bridge | glute_max | hamstrings, abdominals | Floor hip extension. Bodyweight and loaded variants differ in demand. | [source 1](https://www.acefitness.org/resources/everyone/exercise-library/49/glute-bridge/) |
| Bulgarian split squat | quadriceps, glute_max | glute_medius | Rear-foot-elevated split squat. Stance and depth affect emphasis. | [source 1](https://www.acefitness.org/resources/pros/expert-articles/8807/strength-training-the-glutes-an-evidence-based-approach/) |
| Reverse lunge | quadriceps, glute_max | glute_medius | Backward-stepping lunge. Shares substantial movement demands with walking lunges. | [source 1](https://www.acefitness.org/resources/pros/expert-articles/8807/strength-training-the-glutes-an-evidence-based-approach/) |
| Step-up | quadriceps, glute_max | glute_medius | Single-leg step onto a platform. Height and assistance from the trailing leg affect demand. | [source 1](https://www.acefitness.org/resources/everyone/exercise-library/28/step-up/) |
| Goblet squat | quadriceps, glute_max | abdominals, spinal_erectors | Knee and hip extension with the weight held in front of the chest. | [source 1](https://www.acefitness.org/resources/everyone/exercise-library/362/goblet-squat/) |
| Cable, band, or machine hip abduction | glute_medius, glute_minimus | Not separately specified | Moves the leg away from the midline. Cable, band and machine setups differ. | [source 1](https://www.acefitness.org/resources/everyone/exercise-library/38/side-lying-hip-abduction/) |
| Glute-biased back extension / hyperextension | glute_max, hamstrings | spinal_erectors | Assumes a hip-hinge execution on the bench. The name alone does not establish glute bias. | [source 1](https://www.acefitness.org/resources/everyone/exercise-library/317/romanian-deadlift/), [source 2](https://www.physitrack.com/exercise-library/how-to-perform-the-hip-extension-exercise) |
| Cable or band kickback | glute_max | hamstrings | Resisted hip extension behind the body, distinct from sideways hip abduction. | [source 1](https://www.physitrack.com/exercise-library/how-to-perform-the-hip-extension-exercise) |
| Push-up | chest, triceps | shoulders, abdominals | Horizontal pushing with trunk stabilization. Incline and technique change difficulty. | [source 1](https://www.acefitness.org/resources/everyone/exercise-library/body-part/arms/), [source 2](https://www.crossfit.com/essentials/the-burpee) |
| Row variation | back | biceps, shoulders | Horizontal pull. Back is a broad muscle group here, and the exact row variant matters. | [source 1](https://www.acefitness.org/resources/everyone/exercise-library/48/seated-row/) |
| Lat pulldown | back | biceps | Vertical pull. Shares a movement family with pull-ups. | [source 1](https://www.acefitness.org/resources/everyone/exercise-library/158/seated-lat-pulldown/) |
| Pull-up or assisted pull-up | back, biceps | abdominals | Vertical pull using bodyweight or assistance. Not an independent stimulus from pulldowns merely because the name differs. | [source 1](https://www.acefitness.org/resources/everyone/exercise-library/158/seated-lat-pulldown/), [source 2](https://www.acefitness.org/resources/everyone/exercise-library/body-part/arms/) |
| Chest press | chest, triceps | shoulders | Horizontal press. Machine, barbell and dumbbell variants differ in stabilization. | [source 1](https://www.acefitness.org/resources/pros/expert-articles/8972/be-a-chest-day-champion-an-evidence-based-approach-to-training-the-chest/) |
| Overhead press | shoulders, triceps | abdominals | Overhead pressing. Chest is not the intended main target. Standing and seated variants differ. | [source 1](https://www.acefitness.org/resources/everyone/exercise-library/186/seated-shoulder-press/) |
| Lateral raise | shoulders | Not separately specified | Shoulder abduction, distinct from overhead pressing. | [source 1](https://www.acefitness.org/resources/everyone/exercise-library/26/lateral-raise/) |
| Farmer carry | forearm_flexors | abdominals, spinal_erectors, shoulders | Loaded walking with grip and trunk support. This is not a complete list of muscles used in walking. | [source 1](https://hyrox.com/the-fitness-race/) |
| Sled push or pull | quadriceps, glute_max | calves, back, biceps, abdominals | Combined entry. Pushing and rope pulling use different upper-body actions, so these are broad involvement labels. | [source 1](https://hyrox.com/the-fitness-race/) |
| Wall balls | quadriceps, glute_max, shoulders | triceps, abdominals | Squat followed by an overhead throw. Whole-body station work is not isolated muscle training. | [source 1](https://hyrox.com/the-fitness-race/) |
| Walking lunge | quadriceps, glute_max | glute_medius, abdominals | Repeated forward lunges. Loading position affects trunk demand. | [source 1](https://hyrox.com/the-fitness-race/), [source 2](https://www.acefitness.org/resources/pros/expert-articles/8807/strength-training-the-glutes-an-evidence-based-approach/) |
| Burpee broad jump | quadriceps, glute_max, calves | chest, triceps, shoulders, abdominals | Burpee plus a forward jump. Upper-body involvement depends on the floor transition. | [source 1](https://www.crossfit.com/essentials/the-burpee), [source 2](https://hyrox.com/the-fitness-race/) |
| Ski erg | back, triceps, abdominals | shoulders, glute_max, quadriceps | Poling action with trunk and leg contribution. This is not the rowing stroke. | [source 1](https://www.concept2.com/training/articles/skiing-muscles-used) |
| Row erg | quadriceps, glute_max, back | hamstrings, biceps, abdominals | Leg drive, trunk movement and arm pull contribute in sequence. | [source 1](https://www.concept2.com/training/articles/rowing-muscles-used) |
| Box jump | quadriceps, glute_max, calves | hamstrings | Explosive jump and controlled landing, not ordinary hypertrophy sets. | [source 1](https://www.nasm.org/resource-center/exercise-library/box-jumps) |
| Explosive lunge | quadriceps, glute_max, calves | hamstrings, glute_medius | Split-stance jump. Power and landing control are the intended role. | [source 1](https://www.nasm.org/resource-center/exercise-library/box-jumps), [source 2](https://www.acefitness.org/resources/pros/expert-articles/8807/strength-training-the-glutes-an-evidence-based-approach/) |
| Pogo hop | calves | quadriceps | Ankle-dominant repeated hops. Supporting knee control is not equal quadriceps training. | [source 1](https://www.acefitness.org/resources/everyone/exercise-library/73/standing-calf-raises-wall/), [source 2](https://www.nasm.org/resource-center/exercise-library/box-jumps) |
| Calf raise | calves | Not separately specified | Plantar flexion. Straight- and bent-knee variants change emphasis within the calf muscles. | [source 1](https://www.acefitness.org/resources/everyone/exercise-library/73/standing-calf-raises-wall/) |
| Tibialis raise | tibialis_anterior | Not separately specified | Lifts the forefoot toward the shin, distinct from a calf raise. | [source 1](https://www.torbayandsouthdevon.nhs.uk/uploads/25345.pdf) |
| Controlled step-down | quadriceps | glute_max, glute_medius | Controls the descent from a step with hip and knee stabilization. | [source 1](https://www.acefitness.org/resources/everyone/exercise-library/28/step-up/) |
| Banded lateral walk | glute_medius, glute_minimus | glute_max, quadriceps | Sideways stepping against a band. Squat depth changes supporting thigh involvement. | [source 1](https://www.acefitness.org/resources/pros/expert-articles/6936/6-glute-medius-exercises-for-strength-stability/) |
| Dead bug | abdominals | hip_flexors | Trunk bracing while the limbs move. Anti-extension is a movement role, not a muscle name. | [source 1](https://www.acefitness.org/continuing-education/certified/november-2018/7120/spinal-stability-to-brace-or-not-to-brace/) |
| Side plank | obliques | shoulders, glute_medius | Lateral trunk hold with shoulder and hip support. Knee-supported and full versions differ. | [source 1](https://www.acefitness.org/resources/everyone/exercise-library/100/side-plank-modified/), [source 2](https://www.acefitness.org/continuing-education/certified/november-2018/7120/spinal-stability-to-brace-or-not-to-brace/) |

## Selection and dose changes

- A lower/full-body strength composition selects at most one plyometric primer. Existing 3 × 5, effort and rest rules are retained. The prescribed primer renders after warm-up and before main lifting.
- Within generated compositions, a lunge, vertical-pull or hinge family is selected only once. This is a narrow product rule for the duplicated cases, not a ban on shared muscles. Squat plus hip thrust remains supported. Existing equipment, exclusions, required slots and rotation constraints still apply.
- Filtering happens across slots and within multi-exercise slots. If constraints prevent enough exercises, the existing shortage findings remain visible. The engine does not silently restore an excluded or redundant option.
- Missing dose rules now produce a blocking finding. New hybrid outlook generation refuses a selected exercise without a supported dose instead of returning an incomplete prescription.
- The representative review also exposed existing HYROX rules with only sets/effort/rest. Ergs now reuse the existing 250 m station quantity, and conditioning support reuses the existing concrete strength quantities while retaining conditioning effort/rest. A rule with no reps, duration or distance is incomplete and blocks new generation.
- Optional slots fill only the requested remaining exercise count, rather than adding two exercises when one is needed. Default upper-body sessions therefore have five exercises instead of six, retaining the existing minimum and set rules.
- The catalogue is v2, composer v2, dose policy v2 and hybrid builder v3. Assistant prompt v3.9 explains the new fields. Stored prescriptions and accepted plans are not rewritten.

## Review packet

Run the self-contained synthetic review with a new output directory:

```bash
.venv/bin/python scripts/review_workout_v1.py --output-dir artifacts/evaluations/workout_v1_review_new
```

The script uses isolated in-memory SQLite only, builds real running and hybrid intentions for normal and crowded weeks, and captures a general-fatigue candidate without accepting it. It also shows the second normal week to cover the jump-primer correction. All profiles, dates and performance values are synthetic. No model/API calls or application database connection are made.

## Remaining scope

Generic fatigue reduction still preserves the main lifts. It is not targeted quadriceps relief. Automatic muscle-specific volume optimization and lifting-load progression are deferred. The owner still needs to review practicality and preference fit. Prompt v3.9 has no new live-model evaluation, and historical live transcripts remain unchanged.

## Verification and review status

The final focused catalogue/composer/dose/hybrid run passed **50 tests in 68.67 seconds**. The assistant/context/UI and dose regression batch also passed. The earlier broader run passed the workflow tests but found one outdated catalogue-version assertion, corrected and included in the 50-test pass. Test counts overlap.

Final checks after the last dose changes passed **5 tests in 44.17 seconds**:
complete HYROX erg/support quantities, preview/atomic acceptance, fixed HYROX
versus quality-run scheduling and rejection of tampered previews.

The [owner-readable review packet](../evaluations/planning/results/2026-10-20_workout_v1_review.md) contains the normal, crowded and fatigue examples. Full synthetic outputs remain locally under `artifacts/evaluations/2026-10-20_workout_v1_review_3/`. All generated exercises have a work quantity and a known dose classification, and generating the fatigue candidate left its accepted synthetic plan unchanged.

Review exposed a remaining scheduling limitation: demanding lower-body work can precede a quality run on the next day, including across week boundaries. The crowded example occupies all seven days. These observations are visible in the packet, and no claim of ideal recovery or complete release readiness is made. Scheduling policy was not expanded in this bounded composition pass.

No live-model retest, personal application-record writes, database migration, browser/PostgreSQL/full-repository/hosted-CI run, commit or publication. Owner practicality review remains pending.
