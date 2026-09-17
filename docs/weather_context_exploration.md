# Weather Context Exploration

Generated: 2026-09-16

Purpose: enrich Garmin runs with hourly historical weather and air-quality context, then check whether basic weather factors correlate with running performance.

Data source:

- Open-Meteo historical weather API.
- Open-Meteo air-quality API.
- Garmin run start time and approximate location group.

Generated data:

- `data/processed/run_weather_context.csv`

This generated CSV is ignored by Git with the rest of `data/`.

Reproducible command: `python scripts/enrich_run_weather_context.py` or `python scripts/run_pipeline.py --with-weather`.

## Coverage

- Runs total: `86`
- Runs with GPS coordinates: `84`
- Runs enriched with hourly weather: `84`
- Continuous runs enriched with hourly weather: `78`

Weather was fetched by location group, not exact coordinate in the report:

| Location group | Runs | API timezone | API elevation |
| --- | ---: | --- | ---: |
| Sofia | 42 | Europe/Sofia | 596 m |
| Vienna | 37 | Europe/Vienna | 212 m |
| Rome | 1 | Europe/Rome | 51 m |
| Montana | 1 | Europe/Sofia | 151 m |
| Munich | 1 | Europe/Berlin | 519 m |
| Nesebar | 1 | Europe/Sofia | 5 m |
| Pomorie | 1 | Europe/Sofia | 2 m |

## Variables Checked

Weather:

- `temperature_2m`
- `apparent_temperature`
- `relative_humidity_2m`
- `dew_point_2m`
- `precipitation`
- `rain`
- `wind_speed_10m`
- `wind_gusts_10m`
- `weather_code`
- `surface_pressure`
- `api_elevation_m`

Air quality:

- `pm2_5`
- `pm10`
- `nitrogen_dioxide`
- `ozone`
- `european_aqi`

Performance metrics:

- `pace_min_per_km`
- `avgHr`
- `hr_zone_4_plus_pct`
- `efficiency_factor`
- `distance_weighted_efficiency`

Correlation analysis used continuous runs only.

## Strongest Correlations

Positive `pace_min_per_km` means slower pace. Positive `distance_weighted_efficiency` and `efficiency_factor` mean better score.

| Performance metric | Weather metric | N | Pearson | Spearman | Interpretation |
| --- | --- | ---: | ---: | ---: | --- |
| `distance_weighted_efficiency` | `wind_gusts_10m` | 78 | 0.365 | 0.390 | Higher wind gusts coincided with higher endurance-weighted score, likely confounded by long-run timing/location. |
| `distance_weighted_efficiency` | `wind_speed_10m` | 78 | 0.338 | 0.383 | Same as above; not a clean causal signal. |
| `hr_zone_4_plus_pct` | `api_elevation_m` | 78 | 0.363 | 0.363 | Higher-elevation location groups had more zone 4+ share, but this mostly separates cities/routes. |
| `pace_min_per_km` | `api_elevation_m` | 78 | -0.372 | -0.357 | Higher-elevation groups had faster pace, likely location/training-period confounding. |
| `efficiency_factor` | `wind_gusts_10m` | 78 | -0.354 | -0.337 | Wind gusts were associated with lower simple HR-adjusted speed, which conflicts with the distance-weighted score. |
| `pace_min_per_km` | `wind_gusts_10m` | 78 | 0.339 | 0.325 | Higher gusts were associated with slower pace. |
| `distance_weighted_efficiency` | `pm2_5` | 78 | -0.276 | -0.300 | Higher PM2.5 was associated with lower endurance-weighted score. |
| `pace_min_per_km` | `wind_speed_10m` | 78 | 0.286 | 0.283 | Higher wind speed was associated with slower pace. |
| `distance_weighted_efficiency` | `pm10` | 78 | -0.222 | -0.252 | Higher PM10 was weakly associated with lower endurance-weighted score. |
| `pace_min_per_km` | `european_aqi` | 78 | 0.201 | 0.214 | Worse AQI was weakly associated with slower pace. |

## Temperature Buckets

| Temperature bucket | Runs | Avg temp | Avg apparent temp | Avg pace | Avg HR | Avg efficiency score | Avg distance |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `<=5C` | 5 | 1.8 C | -2.0 C | 6.43 min/km | 158 | 1.699 | 4.78 km |
| `5-12C` | 13 | 8.1 C | 5.2 C | 6.08 min/km | 159 | 1.727 | 4.40 km |
| `12-18C` | 27 | 15.7 C | 13.5 C | 6.17 min/km | 158 | 1.753 | 5.03 km |
| `18-24C` | 27 | 21.2 C | 20.9 C | 5.94 min/km | 157 | 1.654 | 4.05 km |
| `>24C` | 6 | 26.5 C | 27.0 C | 6.18 min/km | 157 | 1.648 | 3.97 km |

Temperature does not show a clean relationship with pace. Warmer `18-24C` runs were faster on average, but they were also shorter. Efficiency scores were lower in warmer buckets, which may be more plausible, but still confounded.

## Conclusions

1. Weather enrichment is technically feasible with Open-Meteo.
2. The current Garmin export does not contain usable run-level weather, but Open-Meteo can fill it.
3. The clearest potentially useful weather/context signals are:
   - wind speed / wind gusts
   - PM2.5 / PM10 / AQI
   - apparent temperature or temperature bucket
4. The correlations are not strong enough to add weather directly to the production model yet.
5. Elevation from the weather API should not be used as a performance feature now because it mostly acts as a location/city proxy. Garmin route elevation fields are more relevant.
6. Wind and air quality are worth testing later in a controlled feature experiment, especially after controlling for distance, run type, location, and training phase.

## Recommended Next Step

Do not add weather to the v1 model yet.

Next, run a small modeling experiment:

- base v1 model
- base + temperature/apparent temperature
- base + wind
- base + air quality
- base + weather bundle

Use chronological validation and compare continuous-run metrics. If the gain is not clear, keep weather for reporting/context only.
