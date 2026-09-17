# Runna HYROX Plan Benchmark

Generated: 2026-09-17

Purpose: capture the user's observed Runna 8-week HYROX running-plan pattern and compare it with evidence/professional coaching principles for future workout-library design.

Important: this is a product benchmark, not ground truth. Do not copy the plan blindly. Use it as a useful pattern source to compare against evidence, Garmin data, recovery, HYROX goals, dance load, strength goals, and weather/AQI context.

## User-Reported Runna Plan

Context:

- Plan selected: 8-week HYROX plan.
- Running frequency: 3 runs per week.
- Full details visible only for weeks 1-2 because of free trial.
- Later weeks visible only by workout name / broad total distance and duration.

### Week 1

| Run | Type | Details |
| --- | --- | --- |
| Run 1 | Intervals - 1 km repeats | 5 km total. 1 km warm-up conversational, no faster than `6:35/km`; 90 s walking rest; `3 x 1 km @ 5:30/km` with 90 s walking rest after each; 1 km cool-down conversational. |
| Run 2 | Easy run | 4 km conversational, no faster than `6:35/km`. |
| Run 3 | Long run / progression | 6 km total: 3 km @ `6:20/km`, 2 km @ `5:55/km`, 1 km @ `5:40/km`. |

### Week 2

| Run | Type | Details |
| --- | --- | --- |
| Run 1 | Tempo - progressive run | 5 km total: 2 km @ `6:20/km`, 2 km @ `6:05/km`, 1 km @ `5:40/km`. |
| Run 2 | Easy run | 5 km conversational, no faster than `6:35/km`. |
| Run 3 | Long run | 7 km total: 1 km comfortable, 6 km @ `6:15/km`. |

### Weeks 3-8

| Week | Run 1 | Run 2 | Run 3 |
| --- | --- | --- | --- |
| 3 | Intervals, 6.1 km total, 45-50 min - repeating drop set | 5 km easy run, 30-35 min | 8 km long run, 45-55 min |
| 4 | Intervals, 5.3 km total, 40-45 min - pyramid intervals | 5 km easy run | 6 km long run |
| 5 | Tempo run, 6 km total, including 2 km tempo blocks | 6 km easy run | 8 km long run |
| 6 | Intervals, 7.5 km total - extended kms | 6 km easy run | 10 km long run |
| 7 | Intervals, 7 km - pyramid set | 6 km easy run | 8 km long run |
| 8 | Taper intervals, 6 km | Race | No third run listed |

## Observed Pattern

The plan appears to use a simple but strong running skeleton:

1. one quality session per week,
2. one easy run per week,
3. one long run per week.

Quality session alternates between:

- 1 km repeats,
- progressive tempo,
- drop-set intervals,
- pyramid intervals,
- longer interval work,
- taper intervals.

Long-run progression:

- 6 km -> 7 km -> 8 km -> 6 km -> 8 km -> 10 km -> 8 km -> race week.

This suggests:

- early build,
- a reduced week around week 4,
- another build toward week 6,
- reduction/taper in weeks 7-8.

## Evidence And Coaching Comparison

### Three runs per week is a reasonable skeleton

For a runner also doing HYROX, strength, and dance, 3 weekly runs is a practical default:

- one easy run supports aerobic base and recovery,
- one quality run develops speed/threshold/VO2 qualities,
- one long run develops endurance and fatigue resistance.

Evidence alignment:

- The extracted running evidence supports mostly easy running with limited threshold/high-intensity work.
- Training-intensity distribution evidence suggests high low-intensity volume and smaller amounts of threshold/high-intensity work are generally preferable to threshold-heavy training.
- HIIT evidence in recreational runners supports combining interval work with continuous running, not replacing all continuous running with intervals.

Sources:

- `running_training.md`
- [Training-intensity distribution systematic review](https://pubmed.ncbi.nlm.nih.gov/34749417/)
- [HIIT in recreational endurance runners](https://pubmed.ncbi.nlm.nih.gov/30356547/)

### Runna's public structure matches common coaching structure

Runna's public support docs describe workouts as staged sessions:

- warm-up,
- main session/set,
- recoveries,
- cool-down.

They also classify training focus using common categories:

- speed focus: intervals, hill repeats, VO2 max work, reduced long-run emphasis,
- endurance focus: long runs, threshold/tempo, relaxed recovery,
- balanced focus: tempo, short intervals, moderate long runs.

Sources:

- [Runna workout structure](https://support.runna.com/en/articles/15690947-understand-your-runna-workouts)
- [Runna training focus](https://support.runna.com/en/articles/11598487-how-to-choose-your-training-focus)
- [Runna threshold/interval/tempo explanation](https://support.runna.com/en/articles/8608203-is-my-workout-a-threshold-interval-session-or-tempo-run)

### McMillan-style coaching taxonomy is useful for our library

McMillan organizes running stimuli into:

- endurance,
- stamina,
- speed,
- sprint.

This maps well to our future workout library:

- endurance: easy runs, recovery runs, long runs,
- stamina: steady-state, tempo, cruise intervals, threshold intervals,
- speed: VO2 intervals, fartlek, 5k-pace work,
- sprint: strides, hill sprints, neuromuscular power.

Source:

- [McMillan zones/workouts](https://www.mcmillanrunning.com/zones-workouts-a-runners-guide-to-training-smarter/)

## Long Run Guidance

### When long runs should stay easy

Use mostly easy long runs when:

- total weekly load is high,
- strength/HYROX/dance load is high,
- the week already has intervals or tempo,
- the user is increasing distance,
- recovery, sleep, heat, AQI, or leg soreness is not ideal.

For this user, easy long runs should be the default because HYROX, lower-body strength, glute hypertrophy, and dance already add leg stress.

### When progressive long runs make sense

Progressive long runs, like Runna week 1, can make sense when:

- the long run is not too long relative to current capacity,
- the first part is genuinely comfortable,
- the week does not already contain too much lower-body intensity,
- the goal is to practice finishing stronger or running while tired,
- the progression remains controlled and does not become a race effort.

For HYROX, a mild progression can be useful because race running happens under accumulated fatigue. But it should not turn every long run into a hard workout.

### When long-run distance should decrease

Decrease long-run distance when:

- it is a deload week,
- the quality run is longer/harder than usual,
- dance or lower-body strength load is unusually high,
- the previous week had a long-run increase,
- race/taper week is approaching,
- recovery markers are poor.

The Runna pattern of reducing 8 km to 6 km in week 4 and 10 km to 8 km in week 7 is a useful benchmark for build/recover waves.

## Intervals vs Tempo / Progressive Runs

### When to use intervals

Intervals fit when the goal is:

- 5k speed,
- VO2 max,
- running economy,
- quicker leg turnover,
- HYROX running speed under controlled fatigue.

Good conditions for intervals:

- legs are fresh enough,
- not within 24 hours after heavy lower-body strength if avoidable,
- not during high dance-impact weeks,
- weather/AQI allows hard outdoor breathing,
- there is enough recovery before the next hard lower-body session.

For this user:

- intervals should usually be the main hard run of the week.
- If a HYROX workout already includes hard running, interval intensity should be reduced or replaced by tempo/easy running.

### When to use tempo / threshold / progressive runs

Tempo and progressive runs fit when the goal is:

- sustain faster running for longer,
- improve threshold / stamina,
- improve HYROX ability to keep running after stations,
- avoid very sharp neuromuscular stress from faster intervals.

Good conditions for tempo/progressive work:

- the user is not fresh enough for aggressive intervals but can tolerate controlled effort,
- training focus is endurance or HYROX stamina,
- race-specific running durability is more important than top speed.

For this user:

- tempo/progressive work is highly relevant to HYROX.
- It may be safer than frequent fast interval work when lower-body strength and dance are also present.

### When to alternate them

A simple 4-week quality-run rotation could be:

1. intervals,
2. tempo/progressive,
3. intervals with different structure,
4. reduced/deload quality or easier progression.

The observed Runna pattern broadly follows this idea.

## Interval Types To Include In Our Workout Library

### 1 km repeats

Use for:

- 5k/10k pace development,
- HYROX 1 km segment confidence,
- threshold-to-VO2 overlap depending on pace.

Typical structure:

- warm-up,
- `3-5 x 1 km`,
- walking/jog recovery,
- cool-down.

Watch-outs:

- high mental/physical load,
- pace must be calibrated to current fitness,
- avoid stacking with heavy legs.

### Pyramid intervals

Use for:

- variety,
- pacing control,
- exposing the runner to different rep lengths,
- practicing speed under changing fatigue.

Example structure:

- 200 m / 400 m / 600 m / 800 m / 600 m / 400 m / 200 m,
- or time-based equivalent.

Watch-outs:

- easy to overcook the short reps,
- should have clear pace/effort targets.

### Drop-set intervals

Use for:

- practicing faster running as reps get shorter,
- keeping engagement high,
- HYROX-like fatigue transition work if controlled.

Example:

- 1 km, 800 m, 600 m, 400 m,
- with pace gradually increasing as distance decreases.

Watch-outs:

- can become too intense if the early reps are too fast.

### Tempo intervals / cruise intervals

Use for:

- threshold development,
- safer stamina work,
- 10k/HYROX running durability.

Example:

- `3-5 x 5 min` comfortably hard,
- short easy jog recoveries.

Watch-outs:

- should feel controlled, not like VO2 intervals.

### Progressive runs

Use for:

- pacing discipline,
- finishing strong,
- HYROX fatigue-resistance,
- long-run variation.

Example:

- start easy,
- finish moderate/steady,
- only the final part approaches harder effort.

Watch-outs:

- do not turn easy/long runs into progression runs too often.

### Hill repeats

Use for:

- strength/power,
- form,
- reduced need for exact pace targets,
- useful when flat speed feels risky.

Watch-outs:

- calf/Achilles load,
- should be introduced carefully with dance/plyometrics.

## Initial Recommendation For Our Workout Library

For a HYROX-first plan, the run library should include:

1. easy run,
2. recovery run / run-walk,
3. long easy run,
4. progressive long run,
5. tempo/progressive run,
6. cruise intervals / threshold intervals,
7. 1 km repeats,
8. pyramid intervals,
9. drop-set intervals,
10. hill repeats,
11. strides after easy run,
12. HYROX compromised run.

The planner should select from these based on:

- current week goal,
- recent run volume,
- long-run progression,
- strength/HYROX load,
- dance load,
- weather/AQI,
- recovery notes,
- whether the week is build, maintain, deload, or taper.

## Open Questions For Our Planner

Before converting this into templates, decide:

- whether interval targets use pace, HR, RPE, or a mix,
- whether long runs are time-based or distance-based,
- how to estimate current threshold/5k pace from Garmin data,
- how to handle Sofia vs Vienna heat/AQI/route differences,
- whether HYROX compromised runs replace intervals or count as HYROX sessions,
- how often progression long runs are allowed when glute strength is also a goal.

## Provisional Rule Updates

These are candidates for future planning rules:

1. Default running skeleton: `1 easy + 1 quality + 1 long` when running 3 times/week.
2. Quality run alternates interval and tempo/progressive stimuli across weeks.
3. Long-run progression should wave: build for 2-3 weeks, then reduce.
4. Progressive long runs are allowed but not every week.
5. HYROX-specific running can replace, not add to, the weekly hard run.
6. Easy run stays easy, especially when strength/dance load is high.
7. Interval format should vary, but the physiological target should remain clear.
