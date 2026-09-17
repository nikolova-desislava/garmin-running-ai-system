# Weather, Air Quality, And Altitude Evidence Notes

Purpose: evidence for using heat, AQI, pollution, and altitude/context in reports and planning.

## Sources Extracted

| ID | Source | Tier | Use |
| --- | --- | --- | --- |
| ENV-01 | [Acute effects of exercising in air pollution](https://pubmed.ncbi.nlm.nih.gov/34499337/) | T1 | Health/exercise effects of pollution during MVPA. |
| ENV-02 | [Air pollution and endurance exercise](https://pubmed.ncbi.nlm.nih.gov/40283151/) | T1 | Endurance-specific cardiopulmonary risk framing. |
| ENV-03 | [Impact of air pollution on running performance](https://pubmed.ncbi.nlm.nih.gov/36725956/) | T2 | Performance association with PM2.5/ozone exposure. |
| ENV-04 | [Marathon performance in thermally stressing conditions](https://pubmed.ncbi.nlm.nih.gov/17465598/) | T2 | Heat and running performance relationship. |

## Extracted Findings

### Air pollution can affect exercise response and performance

The acute-exercise-in-air-pollution review found that pollution exposure during moderate-to-vigorous activity can affect pulmonary, cardiovascular, symptom, inflammatory, and exercise-response outcomes, though the evidence varies by pollutant and study design.

The collegiate runner study associated higher PM2.5 and ozone exposure with slower race times, even at levels that may fall within common "good-to-moderate" categories.

Practical implication:

- AQI/PM2.5/ozone should be used as planning context, especially for hard workouts.
- Bad-air days are better candidates for easy indoor work, strength, mobility, or moving the workout time/location.
- The system should flag pollution but avoid over-claiming exact performance penalties from one run.

Confidence: moderate.

### Heat slows endurance performance

The marathon weather review found performance slows as thermal stress rises above cool conditions, with slower runners often affected more. This is very relevant to interpreting pace/HR and planning hard workouts.

Practical implication:

- Hot or high apparent-temperature days should change expectations.
- The planner can recommend easier intensity, shorter intervals, earlier/later timing, hydration emphasis, or indoor alternatives.

Confidence: moderate-high.

### Altitude context should be conservative here

The current source extraction did not prioritize classic altitude-training papers because the user's Sofia/Vienna difference is city-elevation context, not altitude training. Moderate city elevation may affect perception for some people, but it should not be treated like high-altitude adaptation.

Practical implication:

- Keep API elevation as report context, not as a strong planning rule.
- Route elevation gain and terrain are more actionable than city elevation for individual runs.

Confidence: low-moderate for city-altitude planning.

## Planning Rules Supported

1. Use weather/AQI to adjust workout timing, location, and intensity.
2. Avoid key hard workouts during high heat or poor AQI when a safer/easier alternative exists.
3. Treat apparent temperature as more useful than temperature alone.
4. Use AQI/PM2.5/ozone as caution flags, especially for intervals, tempo, long runs, and HYROX-style high ventilation sessions.
5. Keep city/API elevation as context, not a primary model/planning feature.

## Limitations

- Weather and pollution effects vary by individual sensitivity, acclimatization, route, hydration, and exposure time.
- AQI is not the same as personal exposure.
- Evidence supports caution flags more than exact personalized dose-response predictions.
