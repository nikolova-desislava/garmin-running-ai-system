# Evidence-Based Training Rules

Generated: 2026-09-17

Purpose: operational planning rules derived from extracted evidence notes and the user's current goals/preferences.

Primary evidence source folder:

- `knowledge/evidence_sources/extracted/`

These rules are for sports planning support, not medical diagnosis or treatment. Pain, injury symptoms, swelling, or altered movement should trigger conservative plan changes and professional guidance.

## Current User Priority Stack

1. HYROX performance.
2. Running for HYROX.
3. Running speed goals, dance, and glute hypertrophy as equal secondary goals.
4. Mobility, overall strength, and core as supporting goals.

Current running targets:

- HYROX running improvement.
- 5k goal: `25:00`.
- 10k goal: `55:00`.
- Half marathon is a later goal.

Current capacity assumption:

- Usually `5-6` planned strength/running/HYROX workouts per week if recovery supports it.
- Usually `1-3` dance classes per week.
- Avoid `3+` consecutive days made of lower-body strength, hard HYROX, and hard runs.

Evidence basis: `concurrent_training.md`, `running_training.md`, `hyrox_hybrid_training.md`, `dance_load.md`.

## Weekly Structure Rules

### Default week target

Default weekly structure when recovery is normal:

- `2` hard strength/HYROX sessions.
- `2` hard or quality runs, where one may be HYROX-compromised running.
- `1` easy run.
- `0-1` easy strength, rehab, mobility, or prehab-focused session.
- `1-2` dance classes as normal load.

The planner may use `6` strength/running/HYROX workouts only when recent recovery, sleep, soreness, and schedule look good.

Evidence basis: `running_training.md`, `hyrox_hybrid_training.md`, `concurrent_training.md`.

### Hard-session accounting

Count these as hard lower-body or systemic sessions:

- interval runs,
- tempo/threshold runs,
- long runs when materially longer than recent norm,
- hard HYROX sessions,
- heavy lower-body strength,
- high-volume glute/lower-body hypertrophy,
- intense plyometrics,
- demanding dance classes,
- high-heat or poor-AQI hard sessions.

Default upper target:

- `3-4` hard lower-body/systemic sessions per week.

Aggressive upper limit:

- `5` hard lower-body/systemic sessions only for short periods and only if recovery is clearly good.

Evidence basis: `concurrent_training.md`, `running_training.md`, `hyrox_hybrid_training.md`, `dance_load.md`, `environment_context.md`.

## HYROX Rules

### HYROX frequency

Because HYROX is the primary goal:

- Default: at least `1` HYROX-specific session per week.
- HYROX-focused block: up to `2` HYROX-specific sessions per week if running intensity or lower-body strength volume is reduced elsewhere.

HYROX-specific sessions include compromised running, sled/lunge/wall-ball/carry circuits, ski/row erg work, or race-format mixed intervals.

Evidence basis: `hyrox_hybrid_training.md`, `concurrent_training.md`.

### HYROX and running relationship

HYROX planning must keep running central. Do not replace all running with station work.

Default HYROX running emphasis:

- one session that practices running under fatigue or running immediately before/after station work,
- one separate quality run or running-specific interval session when recovery allows,
- one easy aerobic run to support base and recovery.

Evidence basis: `hyrox_hybrid_training.md`, `running_training.md`.

## Running Rules

### Run frequency

Default:

- `3` runs per week when possible:
  - one quality run,
  - one HYROX-compromised or tempo/threshold-style run,
  - one easy run.

If only `2` runs fit:

- prioritize one quality/HYROX-relevant run and one easy/base run.

Evidence basis: `running_training.md`, `hyrox_hybrid_training.md`.

### Intensity distribution

Most running should stay easy or controlled. Avoid turning every run into moderate-hard work.

Planning rule:

- Hard running is capped at `1-2` sessions per week.
- If HYROX-specific work already includes hard running, count it as one of the hard runs.
- Easy runs should stay genuinely easy unless explicitly planned otherwise.

Evidence basis: `running_training.md`.

### 5k and 10k support

For the 5k `25:00` and 10k `55:00` goals:

- include intervals or faster aerobic running, but do not make speed goals override HYROX priority,
- use 5k/10k work that transfers to HYROX running: threshold intervals, controlled VO2-style intervals, and compromised-running sessions,
- build toward longer continuous running only after weekly run frequency is stable.

Evidence basis: `running_training.md`, `hyrox_hybrid_training.md`.

## Strength And Glute Rules

### Lower-body exposure

Default:

- at least `2` lower-body or full-body-with-lower-body exposures per week if recovery allows.

Preferred forms:

- one heavier strength/glute session,
- one full-body or HYROX-strength session with lower-body emphasis.

If recovery is limited:

- replace one lower-body session with upper body, core, mobility, or prehab rather than forcing another leg-heavy day.

Evidence basis: `strength_hypertrophy.md`, `concurrent_training.md`.

### Glute hypertrophy

Glute hypertrophy remains a real goal, but must not sabotage HYROX/running.

Planning rule:

- Track weekly hard glute sets once the planner becomes structured enough.
- Use hip thrust/bridge, hinge, squat/lunge/step-up, and hip-stability patterns across the week.
- Avoid increasing glute volume and run/HYROX intensity in the same week.

Evidence basis: `strength_hypertrophy.md`, `concurrent_training.md`.

### Upper body

Upper body is not the current priority, but should not disappear completely.

Planning rule:

- Include upper-body work inside full-body/HYROX sessions when practical.
- Use upper-body-only sessions mainly when lower-body recovery is too limited for another leg-heavy session.

Evidence basis: user priority stack, `hyrox_hybrid_training.md`, `strength_hypertrophy.md`.

## Session Spacing Rules

### Avoid bad clusters

Avoid `3+` consecutive days made from:

- heavy lower-body strength,
- hard HYROX,
- interval/tempo/long runs,
- intense plyometrics,
- demanding dance classes.

If this cluster appears, insert one of:

- easy run,
- upper body/core,
- prehab/mobility,
- rest,
- light dance only if it is truly light.

Evidence basis: `concurrent_training.md`, `dance_load.md`, user feedback.

### Same-day order

If two sessions happen on the same day:

- put the priority session first.
- if strength/glute adaptation is the priority, lift before endurance.
- if a key run/HYROX workout is the priority, run/HYROX first or separate by several hours.

Evidence basis: `concurrent_training.md`.

### Heavy lower-body before quality runs

Avoid heavy lower-body strength in the `24` hours before key intervals, HYROX race-pace work, or time-trial-style running when possible.

Evidence basis: `concurrent_training.md`, `running_training.md`.

## Dance Rules

Dance is load, not automatic recovery.

Default classification:

- light dance: recovery or skill load,
- moderate dance: lower-body/neuromuscular load,
- hard dance: hard lower-body session.

Planning rule:

- `1-2` dance classes can fit in normal weeks.
- `3` dance classes are best for deload weeks, lower-run weeks, or unusually good-recovery weeks.
- High-impact, high-heels, jump-heavy, or long dance classes should reduce plyometric or hard lower-body load nearby.

Evidence basis: `dance_load.md`, `injury_prevention_prehab.md`.

## Plyometric Rules

Default:

- micro-dose plyometrics `1-2` times per week, not a full separate workout at first.

Placement:

- before strength,
- before a quality run as part of warm-up,
- or in a short technique-focused block on an easy day.

Do not place new/high-volume plyometrics:

- after exhausting lower-body work,
- during high dance-impact weeks,
- within `24-48` hours of hard intervals if soreness is high.

Progression gate:

- landings must stay quiet, controlled, and aligned before increasing volume.

Evidence basis: `plyometrics.md`, `injury_prevention_prehab.md`.

## Prehab, Mobility, And Core Rules

### Prehab

Default:

- short prehab micro-dose `2-4` times per week.

Priority areas:

- feet,
- ankles,
- calves,
- hips,
- single-leg control,
- landing mechanics.

Preferred placement:

- warm-up,
- after easy runs,
- end of strength sessions,
- short home routine.

Evidence basis: `injury_prevention_prehab.md`.

### Mobility

Mobility supports training but is not the main adaptation target.

Planning rule:

- use short mobility blocks where they improve movement quality or recovery,
- avoid replacing key HYROX/running/strength work with long mobility unless recovery or symptoms require it.

Evidence basis: user priority stack, `injury_prevention_prehab.md`.

### Core

Core should usually be integrated, not isolated as a separate full session.

Preferred core patterns:

- anti-extension,
- anti-rotation,
- lateral trunk,
- loaded carries,
- trunk control under fatigue.

Dedicated core-only sessions are optional and should usually stay short.

Evidence basis: `core_training.md`, `hyrox_hybrid_training.md`.

## Weather And AQI Rules

Weather and air quality should influence planning, especially for hard sessions.

Modify or move hard workouts when:

- apparent temperature is unusually high for the user,
- AQI/PM2.5/ozone is poor,
- wind or heat makes target pace/HR expectations unrealistic.

Preferred modifications:

- move workout earlier/later,
- move indoors,
- reduce intensity,
- reduce volume,
- convert hard run to easy run,
- do strength/prehab instead.

Do not over-interpret city elevation as a main planning variable. Route elevation and terrain are more actionable.

Evidence basis: `environment_context.md`.

## Deload And Conservative Adjustment Rules

Use a conservative adjustment when any of these are true:

- `3+` lower-body hard days are clustered,
- sleep/recovery is clearly worse than usual,
- legs are unusually sore or heavy,
- dance load is unexpectedly high,
- weather/AQI makes hard outdoor work riskier,
- run volume and strength volume are both increasing,
- performance drops sharply without an obvious reason.

Deload options:

- reduce hard sessions,
- keep frequency but reduce volume,
- replace intervals with easy running,
- replace lower-body strength with upper body/prehab,
- reduce plyometrics first during high-impact weeks,
- keep light movement if it supports recovery.

Evidence basis: all extracted evidence notes, especially `concurrent_training.md`, `running_training.md`, `injury_prevention_prehab.md`, `dance_load.md`.

## Unknowns To Track

The planner should ask for or infer:

- dance type, duration, and leg impact,
- subjective leg freshness,
- soreness after heavy glute/HYROX sessions,
- whether plyometrics cause calf/ankle soreness,
- whether hard runs after strength underperform,
- whether heat/AQI changes perceived effort,
- weekly time availability.

These are not evidence gaps only; they are personalization variables.
