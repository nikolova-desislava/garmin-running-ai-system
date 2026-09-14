# Agent Experiments

## 2026-09-14: Agent Core Question Test

Purpose: test whether the first CLI agent can answer realistic performance, planning, and evidence questions using the generated project context.

Script:

```bash
python scripts/ask_agent.py --mode <mode> "<question>"
```

Context:

- `artifacts/agent_context/agent_context.md`
- V1 running model artifacts under `artifacts/models/v1_running_performance/`
- Personal profile, planning rules, and evidence sources under `knowledge/`

## Model Decision

Changed the default agent model from `gpt-4.1-mini` to `gpt-6-astra`.

Reason: official OpenAI docs currently describe `gpt-6-astra` as the flagship model for the hardest end-to-end work.

Source: https://platform.openai.com/docs/models

The model can still be overridden with:

```bash
OPENAI_MODEL=<model_name>
```

## Questions Tested

1. `performance`: Have I improved as a runner over the last 6 months?
2. `performance`: What were my best running performances, and should PR runs be considered separately from endurance-efficiency score?
3. `performance`: Why do my PRs usually seem sudden or out of nowhere?
4. `planning`: Is it realistic for me to run 5:00 min/km laps in HYROX by 5 December 2026?
5. `evidence`: What strength training and plyometrics should I prioritize for HYROX, running, dance, glute hypertrophy, and knee/ankle resilience?

## Results

Overall result: `gpt-6-astra` gave better answers than `gpt-4.1-mini`.

Observed improvements:

- More precise distinction between actual Garmin data, v1 model output, and interpretation.
- Better recognition that performance improved in demonstrated capability, but not as a simple linear trend.
- Better separation between endurance-efficiency runs and PR/speed performances.
- Better explanation of sudden PRs as gradual adaptation revealed on occasional breakthrough days.
- Better realism on the HYROX 5:00/km question: ambitious stretch goal, not yet the most likely outcome.
- Better evidence answers with clearer source references and fewer unsupported claims.

Remaining issues:

- Answers can still be too long.
- Evidence answers should continue improving citation clarity.
- Planning answers should keep giving a clear verdict first, then explanation.

## Agent Interpretation Rule Confirmed

The agent should not be based only on the ML model.

- Garmin data describes what actually happened.
- The v1 ML model adds one supporting signal: expected vs actual continuous-run performance.
- The LLM combines data, model output, personal context, and evidence.
- Model results are context for interpretation, not final truth.

This rule is also documented in `knowledge/planning_rules/model_usage.md`.

## Decision

Keep `gpt-6-astra` as the default model for the agent for now.

Agent core is good enough to continue toward context splitting, evidence retrieval, and planning.

## 2026-09-14: Simple Evidence Retrieval

Added lightweight tag/keyword retrieval for `evidence` mode.

Current behavior:

- `performance`, `planning`, and `general` still load `artifacts/agent_context/agent_context.md`.
- `evidence` mode loads personal/planning context plus matched sections from `knowledge/evidence_sources/sources.md`.
- Matching uses source tags and simple question keywords.
- No embeddings or vector database are used yet.

Test question:

```bash
python scripts/ask_agent.py --mode evidence "According to the evidence in my project, what strength training and plyometrics should I prioritize to maximize my HYROX, running, dance, glute hypertrophy, knee and ankle resilience goals?"
```

Result: better source grounding than the previous full-context answer. The agent cited specific evidence links, separated evidence from interpretation, and acknowledged gaps around exact sets/reps, glute hypertrophy programming, and knee/ankle exercise selection.
