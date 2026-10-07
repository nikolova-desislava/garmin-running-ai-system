# Intent-led workout planning foundation

Updated: 2026-10-07. This remains a typed composition boundary rather than a
prompt or load-progression system. The hybrid outlook now consumes its
blueprints to create reviewable Week 1 sessions for the existing weekly draft;
the model prompt, calendar lifecycle, and completed-training measurements remain
separate.

## Flow

The proposed composition flow is deliberately staged:

```text
SessionIntent → WorkoutArchetypeDefinition → purposeful modifiers
             → exact exercise catalogue references
             → SessionDemandProfile → deterministic validation
```

`SessionIntent` now has optional structured fields for one primary stimulus, one
secondary stimulus, and body focus. Existing `primary_quality`, free-text
domains, blocks, and running outlooks remain compatible. The structured fields
are optional until a later consumer is ready to require them.

The intent answers *why* the session exists. It does not select exercises or
sets. An archetype describes a reusable family such as lower body, upper body,
full body, HYROX, running quality, running endurance, or mobility/recovery. Its
slots describe the movement-pattern roles that a later composer may fill.

Modifiers express purposeful changes such as unilateral work, plyometrics,
heavy strength, technical emphasis, compromised running, or a low-leg-fatigue
variant. Each modifier declares where it is permitted, any explicit conflict,
and a small ordinal demand adjustment. This makes the reason for a demand change
visible rather than treating variation as random exercise rotation.

Exercises are resolved by exact IDs from the existing
`knowledge/workout_library/exercise_catalog.yaml`. The adapter preserves the
catalogue source reference, movement patterns, roles, goal tags, muscle tags,
equipment, and compatibility metadata. It does not fuzzy-match free text or
invent an exercise identity.

## Demand and validation contracts

`DemandVector` uses broad `none`, `low`, `medium`, `high`, and `unknown` bands
for lower-body load, upper-body load, aerobic demand, high-intensity demand,
impact, technical complexity, and recovery demand. These are a transparent
planning index, not physiological fatigue scores. The initial archetype values
and catalogue adapter are scaffolding for contract and validation work; they
must be replaced or reviewed against the evidence pack before they influence
recommendations.

`SessionDemandProfile` records the selected archetype, modifiers, exact exercise
keys, source references, and explicit unknowns. Running distance uses
`ExplicitDose`: `unknown` carries no value, while an explicit `0.0` means a
known zero. The calculator only copies an explicitly supplied running dose. It
never infers distance, pace, sets, or embedded HYROX running from completion
status, exercise names, or prescribed quantities.

`validate_workout_candidate` checks stimulus/archetype compatibility, body focus,
modifier applicability and conflicts, required movement-pattern slots, exact
exercise references, and missing demand/distance information. Missing information
produces an advisory finding; a known zero remains a fact. These findings are
local architectural checks, not a replacement for weekly calendar validation.

## Policy layer

`workout_policy.py` adds an evidence boundary around those scaffolds. Each
archetype and modifier has a versioned policy record with a support label
(`evidence_principle`, `application_heuristic`, or `not_established`), rationale,
source references, and explicit limitations. Goal mappings cover the current
running, HYROX, glute, mobility, and dance focus keys and describe candidate
primary/secondary stimuli and archetypes. They are review guidance, not
automatic exercise prescriptions or effect-size claims.

`review_workout_candidate` overlays the policy records on the deterministic
architecture calculation and returns the demand profile, provenance, unknowns,
goal mapping, and advisory/blocking findings together. Goal mismatches remain
advisories because a secondary purpose or a non-preferred archetype can be valid
when the surrounding plan explains it. Unknown goal focuses remain unresolved.

## Composer preview

`workout_composer.py` provides the next read-only step. A
`WorkoutCompositionRequest` supplies the structured intent, optional goal focus,
exact exercise preferences/exclusions, available equipment, and explicitly
requested modifiers. An explicitly known running dose may be supplied, while
the default remains unknown. The composer ranks compatible archetypes using the intent
and goal mapping, fills required and optionally requested slots with exact
catalogue IDs, then returns a `WorkoutComposition` containing the candidate,
selected exercise definitions, policy review, selection reasons, findings, and
unknowns.

The composer now separates broad archetypes from session blueprints. Blueprints
describe the anchor shape of a session and leave the remaining slots open for
goal-specific additions:

- lower-body strength: hinge, squat/lunge, and hip-extension anchors;
- upper-body strength: pull, push, shoulder, and trunk anchors;
- full-body strength: push, pull, hinge, squat/lunge, and trunk anchors;
- HYROX strength support: selected stations plus lower, upper, and trunk support;
- HYROX station technique: controlled station practice;
- HYROX conditioning: multiple stations with a separate conditioning dose.

The exercise catalogue carries exact movement patterns, derived muscle tags,
exercise roles, goal tags, fatigue metadata, equipment, and compatibility notes.
Optional slots are used to satisfy an explicit minimum exercise count; they do
not silently turn a focused technique session into a general strength session.
This structure is deterministic and reviewable. It does not claim that one
exercise combination is universally optimal.

The outlook applies a small deterministic rotation on top of each blueprint.
Weeks keep their required movement anchors, while one exact slot changes when
an approved alternative exists: lower body rotates a knee-dominant,
hip-extension, or hinge option; upper/full-body sessions rotate one pull,
push, shoulder, or lower-body option. HYROX keeps the first selected station as
the anchor and rotates additional station exposure across sleds, wall balls,
lunges, burpee broad jumps, and ergs. This is purposeful catalogue rotation,
not random exercise generation, and saved exclusions/preferences still apply.

The composer does not infer modifiers from a quality label, fuzzy-match an
exercise, or invent a dose. Sets, repetitions, load, pace, running distance,
dates, and calendar insertion remain unknown until a later dose/composition
stage. An unavailable required slot is visible as a blocking finding rather than
being silently substituted.

## Dose boundary

`workout_dose.py` is the typed layer after the composer. It represents
planned exercise quantities, effort, rest, blocks, and session summaries. It
keeps hard working sets, accessory sets, technical attempts, circuit rounds,
and running distance separate so they cannot be added together accidentally.
The default `build_dose_preview` creates the structure with unknown quantities;
it does not make a coaching prescription. `validate_session_dose` checks exact
exercise lineage and summary arithmetic and reports missing classification or
quantity as advisory information.

## Evidence-backed dose examples

`workout_dose_policy.py` adds explicit, read-only examples from the composition
audit: general strength support, upper-body strength, full-body hybrid
strength, HYROX station support, separate station technique, and controlled
run/station conditioning. A caller must choose the template; it is never
selected silently from a quality label. Each rule matches exact catalogue
movement patterns (and exact exercise IDs where a broad pattern would be too
coarse), carries the audit reference, and leaves loads or uncovered station
quantities unknown. Strength-oriented families request at least five exercises
and a 12-set floor with a 15-set target; those numbers are application
heuristics, not an established per-session physiological threshold. Warm-up/
cool-down durations, work/rest, effort cues, rounds, and any explicitly
supported running distance are serializable planned dose. Conditioning rounds
remain separate from strength-set summaries.

These are application heuristics, not proven optimal personal prescriptions.
They are intentionally incomplete where the evidence pack does not support a
quantity. Applying a template therefore produces a reviewable `SessionDose`,
with unknowns and deterministic findings, still outside the production planner
and separate from actual completed exposure.

## Hybrid outlook connection

`hybrid_outlook.py` uses the saved Strength/HYROX day allocation, future
commitments, recovery and availability constraints to create a deterministic
four-week preview. It chooses a small purposeful family sequence: general lower
body strength, an upper/full-body alternative, HYROX station support, and one
occasional controlled conditioning exposure when an active HYROX goal and
adequate recovery support it. Lower-body plyometrics are a secondary stimulus
only when the saved familiarity permits it. Preferred exercises are exact
catalogue IDs and rank choices; they do not override the family or invent
unavailable equipment.

The rotation is recorded on the candidate (`rotation_index` and exact
`rotation_slots`) with a source reference and selection reason, so a later
review can distinguish planned variation from a change in session structure.

The first week is actionable for review and later weeks are provisional. The
preview accounts for completed Strength/HYROX dates and fixed future
commitments without turning either into fabricated planned dose. It is stored
inside the existing `TrainingOutlookRevision` and shown beside the running
outlook. Actionable Week 1 sessions are handed through the existing outlook
snapshot into the generated weekly draft, alongside running; accepting that
draft remains the existing user-controlled step. The outlook does not create
calendar requests directly, alter the model prompt, or hand off provisional
Weeks 2–4. Loads and actual station exposure remain unknown until explicitly
recorded.

## Deliberate boundary

This slice adds no production workout generation, numerical progression policy,
prompt changes, database migration, or paid call. The outlook display is a
read-only review surface and is deliberately distinct from current production
planner inputs. The broad demand bands and dose floors do not claim to predict
an individual's response. A later slice can review combined weekly stress,
accept selected intentions, and add detailed strength/HYROX progression only
after that boundary is approved.
