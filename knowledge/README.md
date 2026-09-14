# Knowledge Layer

This folder separates three kinds of knowledge for the future training agent.

Active files:

- `personal_profile/goals.md`: what the user is training for.
- `personal_profile/preferences.md`: preferred training style, timing, and workout types.
- `personal_profile/constraints.md`: schedule, recovery, equipment, and non-negotiable limits.
- `planning_rules/model_usage.md`: how the v1 ML model should and should not be used.
- `planning_rules/training_plan_rules.md`: planning boundaries and rule decisions.
- `evidence_sources/sources.md`: external sources to later use for RAG.
- `current_week/weekly_inputs.md`: editable current-week inputs for fixed sessions, recovery notes, and availability.

Keep these separate so the agent can distinguish:

- what the data says
- what evidence says
- what you prefer or need
- what rules the planner must follow
