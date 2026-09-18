# Strength And HYROX Workout Library V1

Generated: 2026-09-18

Purpose: define structured concepts, session slots, reusable components, and flexible session templates for HYROX-first strength planning.

Use this markdown for human review. Use `strength_hyrox_workouts.yaml` for planner/frontend integration.

## Structure

The library uses this hierarchy:

```text
concepts -> session slots -> components -> session templates -> selection rules
```

Why:

- concepts explain what a block means,
- slots define workout order,
- components are reusable building blocks,
- templates show valid combinations,
- rules keep the AI from stacking too much fatigue.

## Concepts

### Plyo Primer

Short explosive work done while fresh.

Purpose:

- power,
- landing quality,
- running economy support,
- dance explosiveness.

Placement:

- before strength or quality work,
- 1-2 exercises,
- low volume,
- stop before fatigue.

Avoid when legs/calves/ankles/knees/Achilles are sore, dance impact is high, or the workout already includes hard HYROX lower-body conditioning.

### Prehab / Resilience

Low-fatigue control and capacity work for feet, ankles, calves, hips, knees, and landings.

Placement:

- warm-up,
- finisher,
- after easy runs,
- short home routine.

Default: small and frequent, not exhausting.

### Strength Block

Progressive resistance work for strength, hypertrophy, and movement capacity.

Examples:

- squat / leg press,
- deadlift / Romanian deadlift,
- lunges / split squats,
- hip thrust / glute bridge,
- push/pull upper body.

### HYROX Block

Race-transfer station work.

Examples:

- sled push/pull,
- wall balls,
- walking lunges,
- farmer carries,
- ski/row erg,
- burpee broad jumps.

Hard HYROX blocks count as hard lower-body/systemic work.

### Core / Carries

Integrated trunk and loaded-carry work.

Examples:

- farmer carries,
- suitcase carries,
- Pallof press,
- side planks,
- dead bugs,
- planks.

## Session Slots

1. `prep`: warm-up, mobility, optional plyo primer, light prehab.
2. `main_strength`: main lift or primary strength emphasis.
3. `secondary_strength`: secondary compound, unilateral work, or glute focus.
4. `hyrox_conditioning`: station technique, station block, or strength-endurance.
5. `accessory`: glute isolation, upper accessories, calves, smaller support work.
6. `prehab_core`: prehab, core, carries, or resilience finisher.

## Volume Guardrails

- Normal session: `12-18` hard working sets.
- Bigger session: `18-22` hard working sets.
- Upper cap: `25` hard working sets.
- If a hard HYROX block is added, reduce strength/accessory sets.
- Plyos are low-volume primers, not conditioning.
- Only two strength/HYROX sessions per week should be meaningfully lower-body hard by default.

## Components

### Plyo Primer

Variants:

- low-amplitude hops,
- box jump power,
- explosive lunge power,
- single-leg power.

Use when legs are fresh.

### Prehab / Resilience

Variants:

- ankle/foot/calf,
- hip/knee control,
- landing mechanics,
- mixed lower limb.

Use most weeks as a micro-dose.

### Lower Strength

Variants:

- heavy lower,
- single-leg strength,
- hinge strength.

Use for strength progression when recovery allows.

### Glute Hypertrophy

Variants:

- hip-extension glutes,
- glute accessory,
- glute unilateral.

Use when glute growth fits without hurting run/HYROX quality.

### Upper Body Strength

Variants:

- push/pull,
- upper recovery strength,
- HYROX upper support.

Useful when legs need recovery.

### Core / Carries

Variants:

- loaded carries,
- anti-rotation core,
- anti-extension core.

### HYROX Station Block

Variants:

- lower stations,
- erg/carry stations,
- mixed station technique,
- station strength-endurance.

### HYROX Compromised Running

Variants:

- run plus station,
- station sandwich,
- short race blocks.

Use only when HYROX specificity is the priority and it replaces another hard session.

## Session Templates

### Lower Strength + Glutes

Goal: lower-body strength and glute hypertrophy.

Typical slots:

- prep: optional plyo primer or prehab,
- main strength: lower strength,
- secondary strength: glute hypertrophy / single-leg strength,
- accessory: optional extra glute work,
- prehab/core: optional resilience.

### Full-Body HYROX Strength

Goal: bridge gym strength and HYROX transfer.

Typical slots:

- prep: prehab, optional plyo,
- main strength: lower strength,
- secondary: upper/core/carries,
- HYROX conditioning: station block,
- accessory: optional glute work.

### Upper + Core + Prehab

Goal: train while legs recover.

Typical slots:

- prep: prehab,
- main: upper body,
- secondary: core/carries,
- prehab/core: resilience.

### HYROX Station Technique

Goal: practice stations without turning the workout into a race simulation.

Typical slots:

- prep: prehab,
- HYROX conditioning: low/moderate station technique,
- optional core/carries.

### HYROX Strength-Endurance

Goal: hard HYROX-specific station endurance.

Typical slots:

- prep: prehab,
- optional reduced strength,
- HYROX conditioning: station block, optional compromised running,
- optional core/carries.

Counts as a hard lower-body/systemic day.

## Selection Rules

- Default two-session week: `lower_strength_glute` + `full_body_hyrox_strength`.
- Tired legs week: `upper_core_prehab` + `hyrox_station_technique`.
- HYROX focus week: `full_body_hyrox_strength` + `hyrox_strength_endurance`.
- Glute focus week: `lower_strength_glute` + `upper_core_prehab`.
- Three-session week: at most two high lower-body sessions; use upper/prehab/technique as the third.
- Add plyos only when fresh.
- Add prehab often, but keep it small.
