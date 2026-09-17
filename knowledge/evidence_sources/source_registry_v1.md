# Evidence Source Registry V1

Generated: 2026-09-17

Purpose: candidate source corpus for the future evidence/RAG layer. This is a source discovery registry, not yet the extracted evidence base or final planning rules.

Quality tiers:

- `T1`: systematic review, meta-analysis, umbrella/overview, clinical guideline, or position stand.
- `T2`: peer-reviewed review, controlled trial, cohort/performance analysis, or strong domain-specific study.
- `T3`: official event/professional source used for event format, practical context, or a thin-evidence topic.

Status:

- `candidate`: useful source found, not yet extracted into structured notes.
- `priority`: should be extracted first because it directly affects planning rules.
- `watchlist`: useful but should not drive rules without stronger support.

## Target Corpus Shape

Initial target: `60-75` sources.

Current registry: `77` candidate sources.

Priority extraction order:

1. concurrent training and interference,
2. running training and strength-for-running,
3. HYROX / high-intensity functional training demands,
4. strength and glute hypertrophy,
5. lower-limb injury prevention / prehab,
6. plyometrics,
7. dance load,
8. core training,
9. weather / air-quality context for planning.

## Concurrent Training / Interference

Central question: how to combine endurance, strength, hypertrophy, HYROX-style work, plyometrics, and dance without sabotaging adaptation or recovery.

| ID | Tier | Status | Source | Why it matters |
| --- | --- | --- | --- | --- |
| CT-01 | T1 | priority | [Concurrent training: a meta-analysis examining interference of aerobic and resistance exercises](https://pubmed.ncbi.nlm.nih.gov/22002517/) | Foundational meta-analysis on interference, including modality differences such as running vs cycling. |
| CT-02 | T1 | priority | [The physiological effects of concurrent strength and endurance training sequence: A systematic review and meta-analysis](https://pubmed.ncbi.nlm.nih.gov/28783467/) | Directly informs whether strength or endurance should come first in same-day sessions. |
| CT-03 | T1 | priority | [Effects of concurrent training sequence on VO2max and lower limb strength performance](https://pubmed.ncbi.nlm.nih.gov/36776981/) | Newer meta-analysis on sequence effects for aerobic and lower-limb strength outcomes. |
| CT-04 | T1 | priority | [Concurrent Strength and Endurance Training: Impact of Sex and Training Status](https://pmc.ncbi.nlm.nih.gov/articles/PMC10933151/) | Useful because user-specific conclusions should account for sex/training status rather than generic rules. |
| CT-05 | T1 | priority | [Interference between concurrent resistance and endurance exercise](https://pubmed.ncbi.nlm.nih.gov/24728927/) | Practical variables: recovery between modes, volume, intensity, order, and modality. |
| CT-06 | T1 | candidate | [Effect of Strength and Endurance Training Sequence on Endurance Performance](https://pubmed.ncbi.nlm.nih.gov/39195602/) | Focuses specifically on whether sequence changes endurance outcomes. |
| CT-07 | T2 | candidate | [Concurrent strength and endurance training: from molecules to man](https://pubmed.ncbi.nlm.nih.gov/17095931/) | Mechanistic background for interference; not enough alone for planning rules. |
| CT-08 | T2 | candidate | [Molecular responses to strength and endurance training: are they incompatible?](https://pubmed.ncbi.nlm.nih.gov/19448698/) | Mechanistic framing for why spacing and priority matter. |
| CT-09 | T1 | candidate | [The effects, mechanisms, and influencing factors of concurrent strength and endurance training with different sequences](https://pubmed.ncbi.nlm.nih.gov/41669271/) | Recent semi-systematic review; useful as a modern synthesis, but extract after the core meta-analyses. |

## Running Training

Central question: how to train for 5k, 10k, half marathon, and HYROX running while balancing easy volume, intervals, tempo, long runs, and recovery.

| ID | Tier | Status | Source | Why it matters |
| --- | --- | --- | --- | --- |
| RUN-01 | T1 | priority | [Training-intensity Distribution on Middle- and Long-distance Runners](https://pubmed.ncbi.nlm.nih.gov/34749417/) | Directly relevant to weekly easy/hard distribution for 5k-half marathon training. |
| RUN-02 | T1 | priority | [Polarized vs. Threshold Training Intensity Distribution on Endurance Sport Performance](https://pubmed.ncbi.nlm.nih.gov/29863593/) | Helps decide how much threshold work vs polarized structure to use. |
| RUN-03 | T1 | candidate | [Comparison of Polarized Versus Other Types of Endurance Training Intensity Distribution](https://pubmed.ncbi.nlm.nih.gov/38717713/) | Updated systematic review/meta-analysis on polarized training. |
| RUN-04 | T1 | priority | [How does high-intensity intermittent training affect recreational endurance runners?](https://pubmed.ncbi.nlm.nih.gov/30356547/) | Relevant to interval frequency and HIIT dosage for a recreational runner. |
| RUN-05 | T1 | candidate | [Effectiveness of High-Intensity Interval Training and Continuous Endurance Training for VO2max](https://pubmed.ncbi.nlm.nih.gov/26243014/) | Broad HIIT vs continuous training comparison for aerobic development. |
| RUN-06 | T1 | candidate | [Effects of high-intensity interval training on aerobic capacity and athletic performance in trained athletes](https://pubmed.ncbi.nlm.nih.gov/41540436/) | Useful for trained-athlete HIIT effects, but less runner-specific. |
| RUN-07 | T1 | priority | [Effects of Strength Training on Running Economy in Highly Trained Runners](https://pubmed.ncbi.nlm.nih.gov/26694507/) | Supports strength/plyometric integration for running economy. |
| RUN-08 | T1 | priority | [Effects of Strength Training on the Physiological Determinants of Middle- and Long-Distance Running Performance](https://pubmed.ncbi.nlm.nih.gov/29249083/) | Helps define useful strength modalities for runners. |
| RUN-09 | T1 | priority | [Effect of Strength Training Programs in Middle- and Long-Distance Runners' Economy at Different Running Speeds](https://pubmed.ncbi.nlm.nih.gov/38165636/) | Compares high-load, plyometric, isometric, and combined strength methods. |
| RUN-10 | T1 | candidate | [The Effect of Polarized Training Intensity Distribution on VO2max and Work Economy](https://pubmed.ncbi.nlm.nih.gov/39728866/) | Additional polarized-training synthesis. |
| RUN-11 | T1 | candidate | [Effects of Polarized Training vs. Other Training Intensity Distribution Models](https://pubmed.ncbi.nlm.nih.gov/39714232/) | Scoping review across athlete levels; useful for nuance. |
| RUN-12 | T1 | candidate | [Effects of HIIT Versus SIT on Factors Related to Endurance Performance](https://pubmed.ncbi.nlm.nih.gov/41740126/) | Helps distinguish long-interval HIIT from sprint-interval work. |

## HYROX / Hybrid Fitness

Central question: what capacities HYROX demands, and how many HYROX-specific sessions should be used without overwhelming running/strength goals.

| ID | Tier | Status | Source | Why it matters |
| --- | --- | --- | --- | --- |
| HY-01 | T2 | priority | [Acute physiological responses and performance determinants in Hyrox](https://pubmed.ncbi.nlm.nih.gov/40230601/) | First direct HYROX study; links performance with VO2max, endurance volume, body composition, HR/lactate/RPE. |
| HY-02 | T1 | priority | [High Intensity Functional Training in Hybrid Competitions](https://pubmed.ncbi.nlm.nih.gov/41133555/) | Maps HIFT/hybrid competition evidence, including HYROX-like demands. |
| HY-03 | T1 | candidate | [Biomechanical and Physiological Demands of CrossFit](https://pubmed.ncbi.nlm.nih.gov/42713109/) | CrossFit is not HYROX, but useful for high-intensity functional training stress and monitoring. |
| HY-04 | T1 | candidate | [CrossFit: Predictors of CrossFit Performance](https://pubmed.ncbi.nlm.nih.gov/37368562/) | Helps identify transferable predictors in mixed-modal fitness. |
| HY-05 | T1 | candidate | [The physical demands and physiological responses to CrossFit](https://pmc.ncbi.nlm.nih.gov/articles/PMC11414238/) | Evidence gap map for mixed-modal high-intensity training. |
| HY-06 | T2 | candidate | [Performance Trends and Pacing Evolution in Elite HYROX](https://www.mdpi.com/2076-3417/16/13/6674) | Descriptive HYROX pacing/performance analysis; useful but not a training trial. |
| HY-07 | T3 | priority | [HYROX race format](https://hyrox.com/the-fitness-race/) | Official event format, distances, station order, loads. Needed for specificity. |
| HY-08 | T3 | candidate | [HYROX science report landing page](https://hyrox.com/the-science-of-hyrox/) | Official science-facing HYROX source; useful for locating reports, but should be checked against peer-reviewed evidence. |

## Strength / Hypertrophy / Glutes

Central question: how to get stronger and build glutes while preserving running/HYROX performance.

| ID | Tier | Status | Source | Why it matters |
| --- | --- | --- | --- | --- |
| STR-01 | T1 | priority | [ACSM Position Stand: Resistance Training Prescription for Muscle Function, Hypertrophy, and Physical Performance](https://pubmed.ncbi.nlm.nih.gov/41843416/) | Most important modern overview/position stand for resistance training prescriptions. |
| STR-02 | T1 | candidate | [ACSM Position Stand: Progression models in resistance training for healthy adults](https://pubmed.ncbi.nlm.nih.gov/19204579/) | Older but still useful reference for progression principles. |
| STR-03 | T1 | priority | [Resistance training prescription for strength and hypertrophy: Bayesian network meta-analysis](https://pubmed.ncbi.nlm.nih.gov/37414459/) | Directly informs load, sets, and frequency for strength vs hypertrophy. |
| STR-04 | T1 | priority | [Dose-response relationship between weekly resistance training volume and increases in muscle mass](https://pubmed.ncbi.nlm.nih.gov/27433992/) | Important for weekly set targets and hypertrophy dose. |
| STR-05 | T1 | candidate | [Effects of Resistance Training Frequency on Muscle Hypertrophy](https://pubmed.ncbi.nlm.nih.gov/27102172/) | Frequency guidance for hypertrophy. |
| STR-06 | T1 | priority | [How many times per week should a muscle be trained to maximize muscle hypertrophy?](https://pubmed.ncbi.nlm.nih.gov/30558493/) | More recent frequency meta-analysis; helps separate frequency from volume. |
| STR-07 | T1 | candidate | [Effect of Resistance Training Frequency on Gains in Muscular Strength](https://pubmed.ncbi.nlm.nih.gov/29470825/) | Strength frequency and volume relationship. |
| STR-08 | T1 | priority | [Impact of resistance training on gluteus maximus hypertrophy](https://pubmed.ncbi.nlm.nih.gov/40276368/) | Directly relevant to glute hypertrophy exercise selection. |
| STR-09 | T1 | priority | [Gluteus Maximus Activation during Common Strength and Hypertrophy Exercises](https://pubmed.ncbi.nlm.nih.gov/32132843/) | Exercise-selection source for hip thrusts, step-ups, deadlifts, lunges, squats. |
| STR-10 | T2 | candidate | [Hip thrust and back squat training elicit similar gluteus muscle hypertrophy](https://pubmed.ncbi.nlm.nih.gov/37877099/) | Useful controlled comparison of squat vs hip thrust adaptations. |

## Injury Prevention / Rehab / Prehab

Central question: what ankle, knee, foot, calf, hip, and lower-limb exercises should be used regularly to reduce injury risk while running, dancing, and doing HYROX.

| ID | Tier | Status | Source | Why it matters |
| --- | --- | --- | --- | --- |
| PRE-01 | T1 | priority | [Do Exercise-Based Prevention Programs Reduce Injury in Endurance Runners?](https://pubmed.ncbi.nlm.nih.gov/38261240/) | Key source for what runner injury-prevention programs do and do not prove. |
| PRE-02 | T1 | priority | [Effectiveness of Movement Therapy Interventions and Training Modifications for Preventing Running Injuries](https://pubmed.ncbi.nlm.nih.gov/28912661/) | Important caution: many generic interventions have weak evidence for reducing running injury incidence. |
| PRE-03 | T1 | priority | [Running-Centred Injury Prevention Support](https://pubmed.ncbi.nlm.nih.gov/40225830/) | Scoping review emphasizing individualized, supported, multifactorial prevention. |
| PRE-04 | T2 | priority | [Hip and core exercise programme prevents running-related overuse injuries](https://pubmed.ncbi.nlm.nih.gov/38724071/) | Direct practical relevance for hip/core prehab before runs. |
| PRE-05 | T2 | priority | [Foot Core Training to Prevent Running-Related Injuries](https://pubmed.ncbi.nlm.nih.gov/33156692/) | Directly relevant to foot/ankle resilience. |
| PRE-06 | T1 | priority | [The effect of bracing and balance training on ankle sprain incidence](https://pubmed.ncbi.nlm.nih.gov/30038824/) | Strong practical source for ankle sprain prevention. |
| PRE-07 | T1 | priority | [Preventive interventions for lateral ankle sprains](https://pubmed.ncbi.nlm.nih.gov/36630892/) | Proprioceptive training and bracing evidence. |
| PRE-08 | T1 | candidate | [Proprioceptive Training for the Prevention of Ankle Sprains](https://pubmed.ncbi.nlm.nih.gov/29140127/) | Evidence-based review of proprioceptive ankle work. |
| PRE-09 | T1 | candidate | [Neuromuscular training for preventing ankle joint injuries in athletes](https://pubmed.ncbi.nlm.nih.gov/42558293/) | Recent ankle NMT meta-analysis; useful after checking recency/quality. |
| PRE-10 | T1 | candidate | [Neuromuscular training to enhance deficits in chronic ankle instability](https://pubmed.ncbi.nlm.nih.gov/21939557/) | Useful for ankle instability rehab/prehab logic. |
| PRE-11 | T1 | priority | [Injury prevention programs that include plyometric exercises reduce ACL injury](https://pubmed.ncbi.nlm.nih.gov/36244964/) | Supports landing/plyometric technique as part of lower-limb injury prevention. |

## Plyometrics

Central question: whether plyometrics should be standalone, part of warm-up, or paired with strength; how much is useful for running/dance/HYROX without overloading the legs.

| ID | Tier | Status | Source | Why it matters |
| --- | --- | --- | --- | --- |
| PLY-01 | T1 | priority | [Heavy Resistance Training Versus Plyometric Training for Running Economy and Time Trial Performance](https://pubmed.ncbi.nlm.nih.gov/36370207/) | Directly compares heavy strength and plyometrics for runners. |
| PLY-02 | T1 | priority | [Effect of Strength Training Programs in Runners' Economy at Different Running Speeds](https://pubmed.ncbi.nlm.nih.gov/38165636/) | Includes plyometric vs high-load/combined approaches. |
| PLY-03 | T1 | priority | [Effects of Plyometric Jump Training on Repeated Sprint Ability](https://pubmed.ncbi.nlm.nih.gov/33909274/) | Relevant to HYROX transitions, short accelerations, dance power. |
| PLY-04 | T1 | candidate | [The effects of plyometric training on sprint performance](https://pubmed.ncbi.nlm.nih.gov/22240550/) | Older meta-analysis with practical dose hints for sprint-type outcomes. |
| PLY-05 | T1 | priority | [Training interventions to reduce lower extremity landing injury risk factors](https://pubmed.ncbi.nlm.nih.gov/37304892/) | Helps decide how to teach landings safely. |
| PLY-06 | T1 | candidate | [Plyometric training enhances jump, sprint, and agility performance across surface types](https://pubmed.ncbi.nlm.nih.gov/41369729/) | Useful performance synthesis; not running-specific. |
| PLY-07 | T1 | watchlist | [Effects of plyometric training on track and field performance-related metrics](https://pubmed.ncbi.nlm.nih.gov/42387592/) | Recent source; include after checking full text and quality. |

## Dance Load

Central question: how to treat dance as training load and lower-limb stress when combining it with running, strength, HYROX, and plyometrics.

| ID | Tier | Status | Source | Why it matters |
| --- | --- | --- | --- | --- |
| DAN-01 | T1 | priority | [Injury Prevention Strategies in Dance](https://pubmed.ncbi.nlm.nih.gov/39906979/) | Best source for dance-specific injury prevention strategies. |
| DAN-02 | T2 | priority | [Preventing dance injuries: current perspectives](https://pubmed.ncbi.nlm.nih.gov/24379726/) | Broad dance-health overview: screening, physical training, nutrition/rest, floor, specialized care. |
| DAN-03 | T1 | priority | [Supplemental Training in Dance](https://pubmed.ncbi.nlm.nih.gov/33198891/) | Directly relevant to how strength/conditioning may support dance. |
| DAN-04 | T1 | priority | [Influence of Training Load on Injury Risk in Preprofessional Contemporary Dancers](https://pubmed.ncbi.nlm.nih.gov/41189696/) | Useful for treating dance as load, especially spikes before performances. |
| DAN-05 | T1 | candidate | [Injuries during transition periods in ballet and contemporary dancers](https://pubmed.ncbi.nlm.nih.gov/32339996/) | Supports caution around sudden load transitions. |
| DAN-06 | T1 | candidate | [Prevalence and risk factors of musculoskeletal injuries in modern and contemporary dancers](https://pubmed.ncbi.nlm.nih.gov/38481844/) | Lower-limb/foot/ankle injury profile for contemporary/modern dance. |
| DAN-07 | T1 | candidate | [Injury Occurrence in Modern and Hip-Hop Dancers](https://pubmed.ncbi.nlm.nih.gov/32952721/) | Useful if dance style includes hip-hop or high-impact elements. |
| DAN-08 | T2 | candidate | [Methodological considerations for documenting the energy demand of dance activity](https://pubmed.ncbi.nlm.nih.gov/25999885/) | Helps frame dance as intermittent, variable-intensity work rather than simple cardio. |

## Core Training

Central question: whether dedicated core sessions are needed, or whether core work should be integrated into strength/HYROX/carries/prehab.

| ID | Tier | Status | Source | Why it matters |
| --- | --- | --- | --- | --- |
| CORE-01 | T1 | priority | [Core training and performance: systematic review with meta-analysis](https://pubmed.ncbi.nlm.nih.gov/37867742/) | Broad performance effects of core training. |
| CORE-02 | T1 | priority | [Effects of Core Training on Sport-Specific Performance of Athletes](https://pubmed.ncbi.nlm.nih.gov/36829378/) | Important caution: core improves endurance/balance more than direct sport performance. |
| CORE-03 | T2 | candidate | [Does core strength training influence running kinetics and 5000-m performance?](https://pubmed.ncbi.nlm.nih.gov/19077735/) | Runner-specific trial; useful but small/older. |
| CORE-04 | T1 | candidate | [Effects of isolated and integrated core stability training on athletic performance](https://pubmed.ncbi.nlm.nih.gov/22784233/) | Older systematic review; useful for integrated vs isolated core logic. |
| CORE-05 | T1 | candidate | [The Role of Trunk Muscle Strength for Physical Fitness and Athletic Performance](https://pubmed.ncbi.nlm.nih.gov/26589515/) | Helps decide whether trunk training belongs in main strength work or as accessories. |

## Weather / Air Quality / Altitude Context

Central question: how weather, heat, AQI, and altitude should affect planning, effort expectations, and run timing.

| ID | Tier | Status | Source | Why it matters |
| --- | --- | --- | --- | --- |
| ENV-01 | T1 | priority | [The Acute Effects of Exercising in Air Pollution](https://pubmed.ncbi.nlm.nih.gov/34499337/) | Strongest source for air pollution during moderate/vigorous exercise. |
| ENV-02 | T1 | priority | [Air pollution and endurance exercise](https://pubmed.ncbi.nlm.nih.gov/40283151/) | Endurance-specific review of air pollution risks. |
| ENV-03 | T2 | priority | [Impact of air pollution on running performance](https://pubmed.ncbi.nlm.nih.gov/36725956/) | Directly relevant to performance effects of PM2.5/ozone exposure. |
| ENV-04 | T2 | priority | [Marathon performance in thermally stressing conditions](https://pubmed.ncbi.nlm.nih.gov/17465598/) | Practical temperature-performance relationship for endurance running. |
| ENV-05 | T1 | candidate | [Acute effects of short-term exposure to air pollution while being physically active](https://pubmed.ncbi.nlm.nih.gov/32652130/) | Physical activity plus air pollution interaction review. |
| ENV-06 | T2 | candidate | [Endurance training at altitude](https://pubmed.ncbi.nlm.nih.gov/19519223/) | Useful for understanding altitude effects, but Sofia/Vienna difference is much smaller than classic altitude-training contexts. |
| ENV-07 | T2 | candidate | [Physiological implications of altitude training for endurance performance](https://pubmed.ncbi.nlm.nih.gov/9298550/) | Background on altitude/hypoxia, mostly not direct planning guidance for moderate city elevation. |

## Extraction Plan

For each priority source, extract:

- citation metadata,
- population,
- intervention/exposure,
- outcome,
- practical implications,
- limitations,
- whether the source supports a planning rule,
- confidence level,
- topics/tags for retrieval.

First extraction batch:

1. `CT-01` to `CT-06`
2. `RUN-01`, `RUN-04`, `RUN-07`, `RUN-08`, `RUN-09`
3. `HY-01`, `HY-02`, `HY-07`
4. `STR-01`, `STR-03`, `STR-04`, `STR-08`, `STR-09`
5. `PRE-01`, `PRE-04`, `PRE-05`, `PRE-06`, `PRE-07`
6. `PLY-01`, `PLY-05`
7. `DAN-01`, `DAN-03`, `DAN-04`
8. `CORE-01`, `CORE-02`
9. `ENV-01`, `ENV-03`, `ENV-04`

## Notes For Future RAG

- Do not let the agent retrieve raw source titles only. The useful RAG unit should be structured extracted evidence notes.
- Distinguish source quality in retrieved answers.
- HYROX-specific peer-reviewed evidence is still thin, so HYROX planning rules should combine:
  - official event format,
  - direct HYROX physiological evidence,
  - concurrent training evidence,
  - running/strength/HIFT evidence.
- Dance evidence is also thinner and more heterogeneous; treat dance as lower-limb/intermittent neuromuscular load rather than generic cardio.
- Rehab/prehab evidence should not be phrased as medical diagnosis or treatment. Use it for conservative injury-risk reduction and recommend professional care for pain or symptoms.
