# Data Processing

This project currently builds model-ready running data from a Garmin GDPR export under `data/DI_CONNECT/`. Raw files are treated as immutable and are not edited in place.

## Pipeline Order

Run the full script pipeline from the repository root:

```bash
python scripts/run_pipeline.py
```

This runs:

1. `scripts/build_clean_tables.py`
   - Reads raw Garmin JSON exports.
   - Produces cleaned activity, run, daily context, personal-record, and first-pass run/context tables.
2. `scripts/classify_runs_from_fit.py`
   - Reads Garmin FIT files from `DI-Connect-Uploaded-Files/UploadedFiles_0-_Part1.zip`.
   - Matches FIT detail files to cleaned runs.
   - Produces FIT-derived interval/continuous labels and PR/threshold flags.
3. `scripts/build_running_modeling_table.py`
   - Joins the cleaned run/context table to the FIT classification table.
   - Produces `data/processed/running_modeling_table.csv`.
4. `scripts/build_running_features_table.py`
   - Adds sports-science inspired features to the modeling table.
   - Produces `data/processed/running_features_table.csv`.
5. `scripts/train_v1_running_model.py`
   - Trains the v1 continuous-run random forest model.
   - Produces model artifacts under `artifacts/models/v1_running_performance/`.

## Source Data

Main raw sources:

- `DI-Connect-Fitness/*_summarizedActivities.json`: activity summaries, including run distance, duration, HR, cadence, elevation, training effect, GPS availability, and Garmin PR marker.
- `DI-Connect-Fitness/*_personalRecord.json`: Garmin personal records used for selected running PR flags.
- `DI-Connect-Aggregator/UDSFile_*.json`: daily wellness/activity context such as steps, stress, resting HR, hydration-related fields, and body battery.
- `DI-Connect-Wellness/*_sleepData.json`: sleep duration and sleep score fields.
- `DI-Connect-Wellness/*_healthStatusData.json`: HRV, HR, and respiration context.
- `DI-Connect-Metrics/MetricsMaxMetData_*.json`: running VO2max / max MET context.
- `DI-Connect-Uploaded-Files/UploadedFiles_0-_Part1.zip`: FIT activity detail files used for interval detection.

## Intermediate Tables

`data/processed/running_model_table.csv`

- 86 runs joined to same-day daily context.
- Derived from cleaned activity rows plus daily wellness/sleep/metrics context.
- Includes prior-only rolling training features, so rolling load features do not use future runs.

`data/processed/runs_fit_classified_review.csv`

- 86 runs with matched FIT-derived classification fields.
- Built by matching each cleaned run to a FIT file by start time and distance.
- Includes interval/continuous labels, FIT lap evidence, selected PR flags, and threshold-effort flags.

`data/processed/running_features_table.csv`

- 86 runs with the modeling columns plus sports-science inspired features.
- Adds efficiency and TRIMP/load features.
- Keeps the same one-row-per-run structure.

## Final Modeling Table

`data/processed/running_modeling_table.csv`

- 86 rows, one per run.
- Built with a one-to-one join on `activityId`:
  - left side: `running_model_table.csv`
  - right side: `runs_fit_classified_review.csv`
- Keeps a focused set of modeling and audit columns instead of all raw Garmin fields.

## Kept Columns

The final modeling table keeps:

- identifiers/timing: `activityId`, `run_index`, `run_sequence`, `start_time_local`, `activity_date`, `days_since_first_run`, `weekday`
- basic context: `name`, `locationName`
- model filters: `run_type_fit`, `is_continuous_model_candidate`, `is_clean_aerobic_candidate`, `is_interval_like_fit`, `is_treadmill`
- PR/effort flags: `pr_5k`, `pr_10k`, `pr_longest_distance`, `has_selected_pr`, `threshold_effort_flag`, `pr_or_threshold_flag`
- run outcome/context: distance, duration, moving/elapsed time, pace, speed, HR, zone 4+ share, cadence, stride length, elevation, GPS flag
- prior training history: days since previous run, 7-day and 28-day prior run load, prior 28-day average pace/HR
- recovery/context candidates: resting HR, body battery at sleep end, average stress, sleep hours/scores, HRV, running VO2max/max MET
- FIT audit evidence: matched FIT distance/time/HR, structured short-lap counts, lap distances/paces, classification reason

## Left Out

The final modeling table leaves out:

- raw coordinates and GPS bounds, because they are sensitive and too granular for first-pass modeling
- raw Garmin IDs/UUIDs/device/profile metadata beyond `activityId`
- raw JSON blobs such as split summaries and nested fields
- end-of-day or full-day context fields that may include information after the run, unless specifically selected for later leakage review
- broad raw daily activity totals not currently needed for the first model
- FIT file names, because they include personal export naming details and are only needed for audit/debugging

## Added Columns

`scripts/build_running_modeling_table.py` adds:

- `run_sequence`: chronological run number.
- `days_since_first_run`: continuous time trend feature.
- `is_continuous_model_candidate`: `True` when `run_type_fit == "continuous"`.
- `is_clean_aerobic_candidate`: continuous, not treadmill, and not PR/threshold effort.

`scripts/classify_runs_from_fit.py` adds:

- `run_type_fit`: `continuous` or `interval_like`.
- `is_interval_like_fit`: boolean interval flag.
- `pr_5k`, `pr_10k`, `pr_longest_distance`: selected Garmin running PR flags.
- `has_selected_pr`: true if any selected PR flag is true.
- `threshold_effort_flag`: non-interval run with high HR / high zone 4+ share, currently `avgHr >= 165` or `hr_zone_4_plus_pct >= 0.80`.
- `pr_or_threshold_flag`: true if selected PR or threshold-effort flag is true.

## Interval Split

The interval/continuous split uses FIT lap structure, not manual labels.

`interval_like` means the FIT file contains at least four repeated structured sub-kilometer laps. A structured short lap is currently a meaningful lap from 150m to 900m, excluding normal 1km auto-laps. This works better than summarized-activity pause rules because Garmin summary data cannot distinguish true work/rest intervals from traffic lights, stopping, or GPS noise.

Raw GPS speed variability was tested but was too noisy. Garmin auto-laps were also too broad on their own. The current rule focuses on structured short laps because they most directly reflect intentional interval segmentation.

Current split:

- continuous: 78 runs
- interval-like: 8 runs

## Modeling Candidates

Use these filters for first-pass modeling:

- `is_continuous_model_candidate`: all non-interval runs; useful for the broad improvement model.
- `is_clean_aerobic_candidate`: continuous runs excluding treadmill, PR, and threshold-effort runs; useful for a cleaner aerobic-efficiency sensitivity check.

V1 uses `is_continuous_model_candidate` as the training dataset. `is_clean_aerobic_candidate` remains a useful sensitivity/audit subset.

## Sports-Science Features

`scripts/build_running_features_table.py` adds:

- `efficiency_factor`: speed in meters per minute divided by average HR.
- `distance_weighted_efficiency`: `efficiency_factor * log1p(distance_km)`.
- `avg_hr_reserve_ratio`: average HR relative to estimated HR reserve.
- `banister_trimp`: Banister-style training impulse from duration and HR reserve.
- `rolling_7d_trimp_prior`: prior 7-day TRIMP load.
- `rolling_42d_trimp_prior`: prior 42-day TRIMP load.
- `acute_chronic_trimp_ratio`: prior 7-day TRIMP divided by prior 42-day TRIMP.

Riegel-equivalent and FIT decoupling features were explored but removed from the main feature table because they did not add enough useful signal in the first pass.
