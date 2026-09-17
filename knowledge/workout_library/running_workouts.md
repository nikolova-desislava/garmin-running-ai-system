# Running Workout Library V1

Generated: 2026-09-17

Purpose: reusable running workout templates for the planner and future frontend.

Design choice: keep a small number of top-level workout types and use variants inside each type. This avoids an overly large template list while still allowing variety.

Evidence/pattern inputs:

- `knowledge/evidence_sources/extracted/running_training.md`
- `knowledge/evidence_sources/extracted/hyrox_hybrid_training.md`
- `knowledge/evidence_sources/extracted/concurrent_training.md`
- `knowledge/evidence_sources/runna_hyrox_plan_benchmark.md`
- `knowledge/planning_rules/evidence_based_training_rules.md`

## Intensity Guide

| Label | Practical meaning |
| --- | --- |
| Easy | Conversational, controlled, should not require mental effort to hold. |
| Moderate | Noticeably working but controlled; sustainable. |
| Comfortably hard | Tempo/threshold-style effort; hard but not a race. |
| Hard | Interval effort; requires focus and recovery afterward. |

Use pace targets only when current fitness, route, weather, and recovery make them reasonable. Otherwise prefer RPE/conversation guidance.

## Workout Type: Easy Run

Category: `easy`

Purpose:

- Build aerobic base.
- Add running frequency without heavy fatigue.
- Support recovery between hard lower-body sessions.

Default structure:

- Optional 5 min walk/dynamic warm-up.
- 20-45 min easy conversational running.
- Optional 5 min walk/cool-down.

Variants:

| Variant | Use when | Structure |
| --- | --- | --- |
| Standard easy | Normal aerobic day. | 25-45 min easy. |
| Short recovery easy | Legs are tired, but light movement is useful. | 15-25 min very easy or run/walk. |

Intensity target:

- Easy.
- No faster than conversational effort.

Lower-body load:

- Low to medium, depending on duration and terrain.

Use when:

- The week needs an aerobic run but already has strength/HYROX/dance stress.
- The user is building consistency.
- Weather/recovery does not support hard work.

Avoid or modify when:

- Pain, altered movement, or unusually heavy legs appear.
- AQI/heat makes outdoor running a poor choice.

Progression options:

- Add 5-10 min over time.
- Move from short recovery easy to standard easy.
- Keep pace easy; progress duration before intensity.

Evidence/rule basis:

- `running_training.md`: most running should stay easy.
- `evidence_based_training_rules.md`: easy runs support the 3-run skeleton.

## Workout Type: Long Run

Category: `long`

Purpose:

- Build endurance and fatigue resistance.
- Support HYROX repeated running capacity.
- Prepare gradually for later 10k and half-marathon goals.

Default structure:

- Easy start.
- Main continuous run.
- Optional easy cool-down/walk.

Variants:

| Variant | Use when | Structure |
| --- | --- | --- |
| Easy long run | Default long-run option, especially during high strength/HYROX/dance weeks. | Continuous easy conversational run. |
| Progressive long run | Use occasionally when recovery is good and the goal is finishing stronger. | Start easy, finish moderate; final section controlled, not race effort. |

Intensity target:

- Easy for the easy variant.
- Easy to moderate for the progressive variant.

Lower-body load:

- Medium to high, mostly from duration.

Use when:

- The week needs endurance development.
- Running frequency is stable enough.
- There is enough space from heavy lower-body strength and hard intervals.

Avoid or modify when:

- The week already has too much lower-body load.
- Dance, HYROX, or strength created unexpected soreness.
- Recent long-run distance already increased sharply.
- Heat/AQI makes long outdoor exposure undesirable.

Progression options:

- Increase distance/duration gradually.
- Use build/reduce waves, for example 2-3 build weeks then a reduced week.
- Use progressive variant at most occasionally, not every week.

Evidence/rule basis:

- `running_training.md`: long/easy aerobic work supports endurance.
- `runna_hyrox_plan_benchmark.md`: observed long-run wave pattern and occasional progression.
- `evidence_based_training_rules.md`: long runs count as meaningful lower-body load.

## Workout Type: Tempo Run

Category: `tempo`

Purpose:

- Improve stamina and ability to sustain faster running.
- Support HYROX running under fatigue.
- Support 10k-style endurance and later half-marathon development.

Default structure:

- Warm-up.
- Controlled tempo/progression segment.
- Cool-down.

Variants:

| Variant | Use when | Structure |
| --- | --- | --- |
| Progressive tempo | Good for controlled effort and pacing discipline. | Start comfortable, gradually increase to moderate/comfortably hard. |
| Tempo intervals | Good when continuous tempo feels too demanding. | Repeated tempo blocks with short easy recoveries. |

Intensity target:

- Moderate to comfortably hard.
- Should feel controlled, not like all-out intervals.

Lower-body load:

- Medium to high.

Use when:

- The goal is HYROX stamina or 10k endurance.
- The user needs a quality run but full interval intensity is too much.
- The planner wants a hard-ish run with less sharpness than fast intervals.

Avoid or modify when:

- The user is too tired to control pace.
- The week already includes hard HYROX running.
- It would create 3+ consecutive lower-body hard days.

Progression options:

- Extend total tempo time.
- Add one more tempo block.
- Reduce recovery between tempo intervals.
- Keep effort controlled before making it faster.

Evidence/rule basis:

- `running_training.md`: threshold/tempo work should be limited but useful.
- `runna_hyrox_plan_benchmark.md`: Runna uses tempo/progressive weeks in HYROX plan.
- `evidence_based_training_rules.md`: quality run alternates interval and tempo/progressive stimuli.

## Workout Type: Intervals

Category: `interval`

Purpose:

- Improve 5k speed, VO2-related fitness, pacing, and running economy.
- Practice faster running with recoveries.
- Build confidence around repeated HYROX-style 1 km running.

Default structure:

- Warm-up.
- Repeated hard efforts with recovery.
- Cool-down.

Variants:

| Variant | Use when | Structure |
| --- | --- | --- |
| 400 m repeats | Use for faster running, leg turnover, and 5k support without long sustained reps. | 6-10 x 400 m with walking/jog recovery. |
| 800 m repeats | Use as a bridge between short speed work and 1 km HYROX/10k-style repeats. | 4-6 x 800 m with walking/jog recovery. |
| 1 km repeats | Most HYROX-specific interval option because HYROX uses repeated 1 km runs. | 3-5 x 1 km with walking/jog recovery. |
| Pyramid intervals | Use for variety and different rep lengths. | Shorter-to-longer-to-shorter reps with recoveries. |

Intensity target:

- Hard but controlled.
- Faster than tempo.
- Not all-out sprinting.

Lower-body load:

- High.

Use when:

- Legs are fresh enough.
- The week needs one clear hard run.
- There is enough recovery before/after heavy lower-body strength, HYROX, or demanding dance.

Avoid or modify when:

- Within 24 hours after heavy lower-body strength if avoidable.
- AQI/heat is poor.
- Recent dance/HYROX/strength created calf, ankle, knee, or hip soreness.
- The week already includes hard HYROX running.

Progression options:

- Add one repeat.
- Slightly increase pace only after completing the same structure well.
- Increase total interval volume before making the workout much faster.
- Use deload weeks with fewer reps or shorter total distance.

Evidence/rule basis:

- `running_training.md`: HIIT can improve recreational runner performance when combined with continuous running.
- `runna_hyrox_plan_benchmark.md`: observed 1 km repeats and pyramid interval pattern.
- `evidence_based_training_rules.md`: hard running capped at 1-2 sessions/week; HYROX-specific hard running counts.

## Workout Type: HYROX Compromised Run

Category: `hyrox`

Purpose:

- Practice running while locally fatigued.
- Connect running to station work.
- Build HYROX-specific endurance without separating running and stations completely.

Default structure:

- Warm-up.
- Repeated run + station blocks.
- Cool-down.

Variants:

| Variant | Use when | Structure |
| --- | --- | --- |
| Run-station repeats | Basic HYROX-specific workout. | Repeat controlled run segment plus one station-style movement. |
| Station sandwich | Good when equipment/time is limited. | Run, short station block, run, short station block, run. |

Example movement options:

- farmer carry,
- reverse lunges or walking lunges,
- wall-ball substitute,
- sled substitute where available,
- ski/row erg where available,
- burpee broad jump progression only when appropriate.

Intensity target:

- Moderate to hard.
- Race-specific only when the week is designed for high HYROX load.

Lower-body load:

- High, especially with lunges, sleds, wall balls, or burpee broad jumps.

Use when:

- HYROX is the primary weekly focus.
- The planner wants one hard mixed session instead of a separate interval run.
- Gym/equipment access supports station work.

Avoid or modify when:

- The same week already has hard intervals plus heavy lower-body strength.
- Legs are sore or dance load is high.
- The user needs a pure running-quality week.
- Weather/AQI makes hard outdoor running risky and no indoor option exists.

Progression options:

- Add one round.
- Increase run distance per round.
- Increase station volume slightly.
- Reduce rest.
- Keep one variable changing at a time.

Evidence/rule basis:

- `hyrox_hybrid_training.md`: HYROX is repeated running plus functional stations.
- `concurrent_training.md`: mixed sessions count as both endurance and local muscular load.
- `evidence_based_training_rules.md`: HYROX-specific sessions count as hard days and can replace the hard run.

## Workout Type: Optional Run Add-Ons

Category: `addon`

Purpose:

- Add small supporting work without creating a separate workout.
- Support mobility, resilience, warm-up quality, and future speed development.

Current v1 variants:

| Variant | Use when | Structure |
| --- | --- | --- |
| Short prehab add-on | Most weeks. | 5-10 min feet/ankles/calves/hips after easy run or before strength. |
| Mobility add-on | When stiffness is limiting movement quality. | 5-10 min dynamic mobility before or after easy running. |

Deferred variants:

- Strides after easy run.
- Running drills.
- Hill sprints.

These are intentionally deferred because the user does not want hill repeats or strides yet.

Intensity target:

- Easy to low.

Lower-body load:

- Low unless progressed.

Use when:

- The workout needs a small resilience/mobility component.
- The user wants more frequent work without another gym trip.

Avoid or modify when:

- The add-on starts becoming a workout by itself.
- Calves/ankles/feet are sore.

Progression options:

- Add frequency before volume.
- Keep add-ons short.

Evidence/rule basis:

- `injury_prevention_prehab.md`: short prehab micro-doses are preferred.
- `evidence_based_training_rules.md`: prehab 2-4 times/week, integrated where possible.

## Planner Selection Rules

When running 3 times/week, default to:

1. one easy run,
2. one quality run,
3. one long run.

Quality run selection:

- choose `Intervals` when the week needs speed/5k stimulus and legs are fresh;
- choose `Tempo Run` when the week needs controlled HYROX stamina or recovery is not ideal for sharper intervals;
- choose `HYROX Compromised Run` when HYROX specificity is the priority, and count it as the hard run.

Long-run selection:

- choose easy long run by default;
- choose progressive long run only when recovery is good and the week does not already have too much lower-body intensity.

Add-on selection:

- use prehab/mobility add-ons frequently but keep them short;
- do not introduce strides/hills until the user explicitly wants them.

Deload selection:

- reduce long-run distance/duration;
- reduce interval reps;
- swap intervals for tempo or easy running;
- keep easy run and prehab if recovery benefits from movement.
