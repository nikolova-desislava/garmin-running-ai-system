# Extracted Evidence Notes

Generated: 2026-09-17

These files extract the priority sources from `knowledge/evidence_sources/source_registry_v1.md` into structured, practical notes.

The source registry has `77` candidate sources. The first extraction batch covers the `42` priority source rows. One paper appears in both running and plyometrics (`RUN-09` / `PLY-02`), so the extraction covers `41` unique source documents plus the official HYROX race-format source.

## Files

| File | Topics |
| --- | --- |
| `concurrent_training.md` | Combining endurance, strength, hypertrophy, HYROX, dance, and recovery. |
| `running_training.md` | Running intensity distribution, intervals, and strength for running economy. |
| `hyrox_hybrid_training.md` | HYROX demands and hybrid functional training. |
| `strength_hypertrophy.md` | Strength, hypertrophy, glute training, exercise selection. |
| `injury_prevention_prehab.md` | Running injury prevention, foot/ankle/hip/core prehab, landing safety. |
| `plyometrics.md` | Plyometrics for running, repeated sprint ability, dance/HYROX power, landing mechanics. |
| `dance_load.md` | Dance as load, supplemental training, injury-risk context. |
| `core_training.md` | Dedicated vs integrated core training. |
| `environment_context.md` | Heat, air pollution, AQI, and altitude/context flags. |

## How These Notes Should Be Used

Use these notes as the first RAG corpus, not the raw papers.

The agent should retrieve:

- extracted finding,
- practical implication,
- supported planning rule,
- confidence level,
- limitations,
- source IDs and links.

The planner should not blindly generate plans from source text. It should use derived planning rules, user constraints, recent training data, recovery/context flags, and then cite the evidence notes when explaining the rationale.

## Next Step

Convert the extracted evidence into machine-readable planning rules, likely under:

```text
knowledge/planning_rules/evidence_based_training_rules.md
```

Suggested rule groups:

- weekly hard-session limits,
- run/strength/HYROX spacing,
- glute hypertrophy volume and progression,
- easy/hard running distribution,
- plyometric dosing,
- prehab minimum dose,
- dance load accounting,
- weather/AQI modifications.
