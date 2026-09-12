# Cleaning and Preliminary Analysis Results

## Created Datasets
- `data/processed/activities_clean.csv`: 326 activities, 121 columns.
- `data/processed/runs_clean.csv`: 86 running activities, 129 columns.
- `data/processed/daily_context_clean.csv`: 438 daily context rows, 147 columns.
- `data/processed/running_model_table.csv`: 86 runs joined to candidate daily context, 160 columns.
- `data/processed/running_modeling_table.csv`: 86 runs with focused modeling columns plus FIT-derived run labels and flags, 62 columns.
- `data/processed/running_features_table.csv`: 86 runs with retained efficiency and TRIMP/load features for modeling and analysis, 71 columns.
- `data/processed/personal_records_clean.csv`: 25 Garmin personal record rows with interpreted value units.

All processed files are derived from raw Garmin exports under `data/DI_CONNECT/`. Raw files were not modified.

## Cleaning Choices
- Combined both `summarizedActivities` files into one activity table.
- Converted Garmin timestamps to readable local/GMT datetimes.
- Derived human-readable units:
  - duration fields from milliseconds to minutes
  - distance from centimeters to kilometers
  - speed to m/s and km/h
  - pace to min/km
  - elevation fields from centimeters to meters
- Added running flags, treadmill flag, GPS-availability flag, month, weekday, HR-zone minutes/percentages, and zone 4+ share.
- Flattened sleep score fields from `sleepData`.
- Flattened HRV/HR/respiration metrics from `healthStatusData`.
- Flattened useful daily UDS fields for body battery, stress, hydration, and respiration.
- Added prior-only rolling run features for 7-day and 28-day run distance/duration plus 28-day average pace/HR.
- Removed `biometricVo2Max` from the model-facing tables because it appears to be a Garmin fitness-age estimate rather than the activity/running VO2max signal.
- Used `body_battery_sleepend` as the first-pass recovery/readiness body battery feature instead of `body_battery_startofday`, which can be low when Garmin's day starts before sleep has finished.

## Dataset Overview
- Activity date range: 2025-06-25 to 2026-09-02.
- Daily context date range: 2025-06-24 to 2026-09-04.
- Activity mix:
  - strength training: 139
  - running: 84
  - treadmill running: 2
  - dance: 52
  - walking: 17
  - tennis: 13
  - cycling: 7
  - jump rope: 7
  - HIIT: 4

## Running Summary
- Running rows: 86.
- Mean run distance: 4.43 km.
- Median run distance: 4.01 km.
- Mean pace: 6.04 min/km.
- Median pace: 6.10 min/km.
- Mean average HR: 157 bpm.
- Mean max HR: 175 bpm.
- Mean zone 4+ share: 57%.
- GPS is available for 84 of 86 runs.
- Main running locations: Sofia and Vienna, with a few runs in Rome, Montana, Munich, Nesebar, and Pomorie.

## Heart Rate Over Time
- The notebook now includes a running heart-rate trend plot with average HR, max HR, and a 10-run rolling average HR.
- Average run HR is fairly stable overall: mean 157 bpm, median 157 bpm, with most runs between 154 and 161 bpm.
- Splitting the 86 runs into early/middle/recent thirds:
  - Early: average HR 158 bpm, average max HR 176 bpm, average distance 3.26 km.
  - Middle: average HR 157 bpm, average max HR 175 bpm, average distance 4.97 km.
  - Recent: average HR 156 bpm, average max HR 174 bpm, average distance 5.09 km.
- This suggests average HR has not risen despite longer recent runs, which may be a useful running-efficiency signal, but this still needs route, elevation, workout intent, and weather context before drawing conclusions.
- Average HR is strongly correlated with zone 4+ share (0.900), moderately correlated with aerobic training effect (0.494) and cadence (0.489), and only weakly correlated with pace (-0.108). This supports modeling pace, effort, and workout type together rather than interpreting HR alone.

## FIT-Based Run Classification
- Added `scripts/classify_runs_from_fit.py` to parse Garmin FIT files directly from `DI-Connect-Uploaded-Files/UploadedFiles_0-_Part1.zip`.
- Created `data/processed/fit_activity_summaries.csv` and `data/processed/runs_fit_classified_review.csv`.
- Matched FIT detail files to all 86 cleaned runs by start time and distance.
- Replaced manual-date interval labeling with a FIT-derived classifier.
- The current classifier intentionally prioritizes precision over recall:
  - `interval_like`: repeated structured sub-kilometer laps.
  - `continuous`: no structured short-lap interval pattern.
- Raw GPS speed variability and Garmin auto-laps were too noisy to use directly, so the primary interval signal is now manual/structured lap shape from FIT data.
- PRs and threshold-effort markers are separate flags rather than primary run types:
  - `pr_5k`
  - `pr_10k`
  - `pr_longest_distance`
  - `threshold_effort_flag`
  - `pr_or_threshold_flag`

Current FIT-derived label counts:
- Continuous: 78
- Interval-like: 8

Current flag counts:
- 5k PR: 7
- 10k PR: 2
- Longest-distance PR: 7
- Any selected PR flag: 13
- Threshold-effort flag: 13
- PR or threshold-effort flag: 21

Current interval-like runs from FIT structure:
- 2026-03-21
- 2026-04-18
- 2026-05-26
- 2026-06-24 treadmill
- 2026-06-29 treadmill
- 2026-07-25
- 2026-08-03
- 2026-08-16

## Daily Context Coverage on Run Days
- Sleep duration / sleep score / sleep stress: 84 of 86 runs.
- HRV and health-status HR: 66 of 86 runs.
- Resting HR and stress: 86 of 86 runs.
- Body battery at sleep end: 84 of 86 runs.
- Activity VO2max and running VO2max from metrics data: 83 of 86 runs.

## Preliminary Correlations With Pace
Lower pace is faster, so negative correlations indicate faster runs.

Strongest exploratory relationships:
- Anaerobic training effect: -0.674
- Average stride length: -0.517
- Average run cadence: -0.475
- Duration: 0.604
- Distance: 0.512
- Prior 28-day average pace: 0.520
- Elevation gain: 0.424

Recovery/context correlations were weaker in this first pass:
- Resting HR: -0.234
- Stress average: -0.205
- Sleep recovery score: -0.137
- HRV: -0.099
- Body battery at sleep end: -0.090
- Total sleep hours: -0.005

These are associations only. They are not causal claims and may reflect workout type, route choice, effort level, or data timing.

## Modeling Implications
- The running activity data is strong enough to support an initial exploratory running capability model.
- The first target should probably not be raw pace alone, because pace is heavily affected by workout intent, distance, hills, and effort.
- Better initial target candidates:
  - HR-adjusted pace / running efficiency
  - pace conditioned on distance, HR, elevation, and workout type
  - trend in running performance over time
- Same-day daily context needs leakage review before modeling. End-of-day body battery, total steps, daily stress totals, and similar fields may include information from after the run.
- Personal record values now include `value_unit_guess` and `value_display`; running PR values are seconds, so the current 5k PR `1633.654` is `27:13.65`.
- GPS should be kept for later weather/AQI/elevation enrichment, but raw coordinates should not be used directly as first-model features.

## Open Questions
- How should we classify workout intent: easy, tempo, long, race/time trial, treadmill, etc.?
- Which daily context fields are available before morning/evening runs?
- Should treadmill runs be included, excluded, or modeled separately?
- Should we add weather and air quality enrichment before the first ML baseline, or after a first internal-data-only baseline?
