# Sofia vs Vienna Running Context Analysis

Generated: 2026-09-16

Purpose: check whether runs in Sofia look harder than runs in Vienna because of weather, air quality, altitude/elevation, or route/road-quality proxies.

Input data:

- `data/processed/run_weather_context.csv`
- FIT-derived run classification and speed-variability fields from `data/processed/runs_fit_classified_review.csv`

This analysis uses continuous Sofia/Vienna runs only.

## Important Caveats

- This is observational and confounded by route, date, training phase, effort, distance, and workout intent.
- Road quality is not directly measured. The closest available proxies are pause share, speed variability, and fast/slow transition metrics.
- API elevation is city-level context, not route hilliness. Route hilliness is better represented by Garmin elevation gain per km.
- Air quality is hourly Open-Meteo context at the location group, not a personal exposure sensor.

## Sample

| Subset | Runs |
| --- | ---: |
| Sofia continuous runs | 39 |
| Vienna continuous runs | 34 |
| Clean aerobic Sofia/Vienna runs | 53 |

## City Comparison

All continuous runs:

| Metric | Sofia | Vienna | Sofia - Vienna |
| --- | ---: | ---: | ---: |
| Runs | 39 | 34 | 5 |
| Distance | 3.73 km | 5.42 km | -1.69 km |
| Pace | 5.88 min/km | 6.29 min/km | -0.41 min/km |
| Average HR | 159.2 bpm | 156.5 bpm | +2.7 bpm |
| Zone 4+ share | 0.653 | 0.520 | +0.133 |
| Distance-weighted efficiency | 1.616 | 1.815 | -0.199 |
| API elevation | 596 m | 212 m | +384 m |
| Route elevation gain | 3.23 m/km | 9.86 m/km | -6.62 m/km |
| Temperature | 17.7 C | 14.2 C | +3.5 C |
| Apparent temperature | 17.0 C | 11.5 C | +5.4 C |
| PM2.5 | 9.45 | 9.86 | -0.42 |
| PM10 | 12.31 | 13.16 | -0.84 |
| European AQI | 31.3 | 34.6 | -3.3 |
| Wind speed | 5.66 km/h | 11.22 km/h | -5.56 km/h |
| Pause share | 0.103 | 0.074 | +0.029 |
| Speed CV | 0.127 | 0.106 | +0.021 |

Clean aerobic subset:

| Metric | Sofia | Vienna | Sofia - Vienna |
| --- | ---: | ---: | ---: |
| Runs | 27 | 26 | 1 |
| Distance | 3.51 km | 4.62 km | -1.11 km |
| Pace | 5.86 min/km | 6.28 min/km | -0.42 min/km |
| Average HR | 157.2 bpm | 155.0 bpm | +2.3 bpm |
| Zone 4+ share | 0.581 | 0.462 | +0.119 |
| Distance-weighted efficiency | 1.598 | 1.722 | -0.124 |
| Temperature | 19.2 C | 14.7 C | +4.5 C |
| Apparent temperature | 18.9 C | 12.1 C | +6.8 C |
| Pause share | 0.133 | 0.084 | +0.048 |
| Speed CV | 0.142 | 0.108 | +0.034 |

## What Looks Plausible

### 1. Heat / apparent temperature

Sofia runs are consistently warmer:

- all continuous runs: `+3.5 C` actual, `+5.4 C` apparent
- clean aerobic runs: `+4.5 C` actual, `+6.8 C` apparent

This is the strongest weather explanation in the current comparison. It also matches the subjective feeling that Sofia running can feel harder even when pace is not slower.

### 2. City altitude, but not route hilliness

Sofia's API elevation is much higher than Vienna's:

- Sofia: `596 m`
- Vienna: `212 m`
- difference: `+384 m`

But Garmin route elevation gain is lower in Sofia:

- Sofia: `3.23 m/km`
- Vienna: `9.86 m/km`

So this does not look like a "Sofia routes are hillier" story. City altitude might contribute a little, but this dataset cannot separate altitude from city/training-period effects cleanly.

### 3. Stop/start or surface/context friction

Sofia has higher speed variability and pause share:

- pause share: `0.103` in Sofia vs `0.074` in Vienna
- speed CV: `0.127` in Sofia vs `0.106` in Vienna
- clean aerobic speed CV: `0.142` in Sofia vs `0.108` in Vienna

This could reflect road crossings, uneven pacing, route interruptions, surface quality, GPS artifacts, or workout behavior. It is the best available proxy for "road quality / city friction", but it is not direct evidence of road surface quality.

### 4. Air quality is not worse on average in this subset

The simple city averages do not show worse Sofia air quality:

- PM2.5 is almost the same: Sofia `9.45`, Vienna `9.86`
- PM10 is almost the same: Sofia `12.31`, Vienna `13.16`
- European AQI is slightly lower in Sofia: `31.3` vs `34.6`

This does not mean air quality is irrelevant. It means the current matched hourly data does not show a simple "Sofia average AQI is worse" pattern for the runs in this export. Specific bad-air days may still matter more than city averages.

## Correlation Signals

Within Sofia, the strongest context/performance correlations are mostly speed-variability and pause proxies:

| Location | Performance metric | Context metric | Spearman |
| --- | --- | --- | ---: |
| Sofia | Pace | Speed p90-p10 | -0.620 |
| Sofia | Pace | Pause share | -0.582 |
| Sofia | Pace | Speed CV | -0.569 |
| Sofia | HR zone 4+ share | Wind gusts | 0.457 |
| Sofia | HR zone 4+ share | Wind speed | 0.379 |
| Sofia | Average HR | Wind gusts | 0.374 |

The negative correlations with pace mean those Sofia runs were faster when speed variability/pause share were higher. That probably reflects effort or workout structure, not that pausing improves performance.

The wind/HR correlations are more plausible: windier Sofia runs tended to have more high-HR work, but the sample is small.

## Small Controlled Model Check

I fit small ridge models with chronological validation using location, distance, recent training load, weather, air quality, route elevation gain, pause share, and speed variability.

| Target | Test rows | MAE | R2 |
| --- | ---: | ---: | ---: |
| Pace | 22 | 0.431 min/km | -0.570 |
| Distance-weighted efficiency | 22 | 0.079 | 0.873 |
| Average HR | 22 | 4.56 bpm | -0.326 |

The model result is not reliable enough to make feature decisions yet. The efficiency model fits best, but distance dominates that target, so it should not be over-interpreted.

## Conclusion

Your intuition is partly supported, but not in the simplest way.

The current data suggests Sofia may feel harder mainly because of:

1. warmer actual and apparent temperature,
2. higher city altitude than Vienna,
3. more stop/start or pacing variability,
4. possibly wind effects on HR in specific Sofia runs.

It does not currently support:

1. Sofia being hillier by route elevation gain,
2. Sofia having worse average air quality during the recorded runs,
3. adding these context variables directly to the production ML model yet.

## Recommended Next Step

Keep weather and city-context features out of the main model for now, but add them to reporting/context analysis.

For the model, the next clean experiment should test a small context bundle with chronological validation:

- apparent temperature or temperature bucket,
- wind speed/gust bucket,
- PM2.5 or AQI bucket,
- pause/share or speed-variability proxy,
- location group as a diagnostic feature only, not as a training recommendation feature.

If that improves out-of-time validation, then promote only the useful non-leaky features into the model.
