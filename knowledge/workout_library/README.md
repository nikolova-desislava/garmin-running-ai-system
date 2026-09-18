# Workout Library

Reusable workout templates for the planner and future frontend.

Active files:

- `running_workouts.md`
- `running_workouts.yaml`
- `strength_hyrox_workouts.md`
- `strength_hyrox_workouts.yaml`

Design principle:

- Keep a small number of top-level workout types.
- Use variants inside each type.
- Let the planner select workouts based on goals, recovery, recent training, dance load, strength load, weather/AQI, and available equipment.

The library is not a completed plan by itself. It defines the menu of workouts the planner can choose from.

Use markdown files for human-readable reasoning and YAML files for structured planner/frontend integration.
