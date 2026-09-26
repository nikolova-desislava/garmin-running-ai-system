from __future__ import annotations

from dataclasses import dataclass
from datetime import date, time, timedelta
import json
import math
import os
import re
import tempfile
from pathlib import Path
from uuid import UUID

from dotenv import load_dotenv
from openai import OpenAI

from garmin_training.workout_library import load_workout_libraries
from garmin_training.planner_output import PlanOutput
from garmin_training.plan_rendering import render_plan_markdown


CONTEXT_PATHS = [
    Path("knowledge/current_week/weekly_inputs.md"),
    Path("knowledge/personal_profile/preferences.md"),
    Path("knowledge/personal_profile/constraints.md"),
    Path("knowledge/personal_profile/exercise_preferences.yaml"),
    Path("knowledge/planning_rules/model_usage.md"),
    Path("knowledge/planning_rules/training_plan_rules.md"),
    Path("knowledge/planning_rules/evidence_based_training_rules.md"),
    Path("knowledge/evidence_sources/sources.md"),
    Path("knowledge/evidence_sources/extracted/README.md"),
    Path("knowledge/workout_library/running_workouts.md"),
    Path("knowledge/workout_library/running_workouts.yaml"),
    Path("knowledge/workout_library/strength_hyrox_workouts.md"),
    Path("knowledge/workout_library/strength_hyrox_workouts.yaml"),
    Path("knowledge/workout_library/exercise_catalog.yaml"),
    Path("knowledge/workout_library/exercise_composition_rules.yaml"),
    Path("artifacts/reports/performance_report.md"),
]

PLAN_REQUIRED_SECTIONS = [
    "# Weekly Training Plan",
    "## Summary",
    "## Weekly Schedule",
    "## Session Details",
    "## Load Check",
    "## Risk Flags",
    "## Adjustments",
    "## Rationale",
]

PLAN_OUTPUT_SCHEMA = """# Weekly Training Plan

## Summary
- Focus:
- Main risk:
- Weekly structure:

## Weekly Schedule

| Day | Session | Type | Intensity | Duration | Notes |
| --- | --- | --- | --- | --- | --- |

## Session Details

### Monday
- Session:
- Purpose:
- Main exercises / run format:
- Keep easy if:
- Evidence/rule basis:

Repeat the same subsection shape for every day in the week.

## Load Check
- Hard lower-body sessions:
- Runs:
- Strength/HYROX:
- Dance:
- Prehab/plyos:
- Recovery days:

## Risk Flags
- Too many hard days:
- Strength too close to intervals:
- Dance load:
- Weather/AQI:
- Recovery:

## Adjustments
- If tired:
- If legs are sore:
- If AQI/heat is bad:
- If short on time:

## Rationale
Short explanation of why the week is structured this way.
"""

PLAN_JSON_SCHEMA = """{
  "week_start": "YYYY-MM-DD",
  "week_end": "YYYY-MM-DD",
  "focus": "short string",
  "main_risk": "short string",
  "sessions": [
    {
      "day": "Monday",
      "date": "YYYY-MM-DD",
      "source_session_id": null,
      "calendar_request_id": null,
      "workout": null,
      "is_fixed": false,
      "session": "short session name",
      "template_id": "easy_run | intervals | lower_strength_glute | rest | etc",
      "type": "run | strength | hyrox | dance | recovery | rest | prehab | mixed",
      "intensity": "easy | moderate | hard | very_easy | variable",
      "duration_min": 30,
      "lower_body_load": "low | low_to_medium | medium | medium_to_high | high | none",
      "exercises": [
        {
          "name": "exercise name",
          "sets": 2,
          "reps": "6-8",
          "duration": null,
          "notes": "optional"
        }
      ],
      "run_format": "warm-up/main set/recovery/cool-down details, or null",
      "purpose": "why this session exists",
      "fallback": "what to do if tired/sore/short on time"
    }
  ],
  "load_check": {
    "hard_lower_body_sessions": "summary",
    "runs": "summary",
    "strength_hyrox": "summary",
    "dance": "summary",
    "prehab_plyos": "summary",
    "recovery_days": "summary"
  },
  "risk_flags": {
    "too_many_hard_days": "summary",
    "strength_too_close_to_intervals": "summary",
    "dance_load": "summary",
    "weather_aqi": "summary",
    "recovery": "summary"
  },
  "adjustments": {
    "if_tired": "summary",
    "if_legs_sore": "summary",
    "if_aqi_heat_bad": "summary",
    "if_short_on_time": "summary"
  },
  "rationale": "short explanation"
}"""

ALLOWED_EXTERNAL_TEMPLATE_IDS = {
    "rest",
    "recovery",
    "completed_run",
    "dance",
    "pole_dance",
    "mobility",
    "prehab",
    "custom",
}

ALLOWED_SESSION_TYPES = {
    "run",
    "strength",
    "hyrox",
    "dance",
    "recovery",
    "rest",
    "prehab",
    "mixed",
}

ALLOWED_INTENSITIES = {
    "very_easy",
    "easy",
    "moderate",
    "hard",
    "variable",
    "not_reported",
}

ALLOWED_LOWER_BODY_LOADS = {
    "none",
    "low",
    "low_to_medium",
    "medium",
    "medium_to_high",
    "high",
    "not_reported",
}

EXERCISE_REQUIRED_SESSION_TYPES = {"strength", "hyrox", "mixed"}

PLANNING_WINDOW_OPTIONS = {
    "next_7_days": "Next 7 days",
    "next_calendar_week": "Next calendar week",
    "current_week": "Current week",
}


@dataclass(frozen=True)
class PlanGenerationResult:
    plan_id: UUID
    version_id: UUID
    version_number: int
    status: str
    markdown_path: Path | None
    json_path: Path | None
    export_warning: str | None = None


PLANNER_INSTRUCTIONS = (
    "You are a conservative running, HYROX, strength, and dance training planner. "
    "Create a practical weekly plan using only the provided context. "
    "Respect completed workouts, fixed sessions, recovery notes, goals, preferences, evidence-based rules, and planning rules. "
    "Treat active structured goals and their ascending priorities in the planning snapshot as authoritative; paused goals are not planning priorities. "
    "Do not invent fixed calendar events. Do not prescribe medical treatment. "
    "If information is missing, make a reasonable conservative assumption and mention it briefly. "
    "Return exactly one JSON object matching the response schema, without markdown or code fences. "
    "For strength/HYROX sessions, provide concrete exercises with sets/reps or duration, but do not assign weights unless provided. "
    "Include evidence/rule citations in purpose, alternatives in fallback, and a concise overall rationale. "
    "Python preserves protected prescriptions and fixed fields. Construct the remaining schedule to satisfy weekly targets and goals. "
    "Keep explanations concise and avoid repeating the schedule in summaries."
)


def load_planning_context() -> str:
    context_parts = []
    for path in CONTEXT_PATHS:
        if not path.exists():
            continue
        text = path.read_text()
        context_parts.append(f"# {path}\n\n{text}")
    return "\n\n".join(context_parts)


def format_workout_menu() -> str:
    libraries = load_workout_libraries()
    sections = []

    running = libraries["running_workouts"]
    sections.append("## Running Workout Menu")
    for workout in running["workouts"]:
        variants = ", ".join(variant["id"] for variant in workout.get("variants", []))
        sections.append(
            "\n".join(
                [
                    f"- `{workout['id']}`: {workout['name']}",
                    f"  - category: `{workout['category']}`",
                    f"  - lower_body_load: `{workout['lower_body_load']}`",
                    f"  - duration_range_min: `{workout['duration_range_min'][0]}-{workout['duration_range_min'][1]}`",
                    f"  - variants: {variants}",
                ]
            )
        )

    strength_hyrox = libraries["strength_hyrox_workouts"]
    sections.append("\n## Strength/HYROX Session Template Menu")
    for template in strength_hyrox["session_templates"]:
        slot_summary = []
        for slot_id, component_refs in template.get("slots", {}).items():
            if component_refs:
                slot_summary.append(f"{slot_id}={','.join(component_refs)}")
        sections.append(
            "\n".join(
                [
                    f"- `{template['id']}`: {template['name']}",
                    f"  - goal: {template['goal']}",
                    f"  - lower_body_load: `{template['lower_body_load']}`",
                    f"  - typical_duration_min: `{template['typical_duration_min'][0]}-{template['typical_duration_min'][1]}`",
                    f"  - hard_sets_target: `{template['set_guidance']['target_hard_sets'][0]}-{template['set_guidance']['target_hard_sets'][1]}`",
                    f"  - upper_set_cap: `{template['set_guidance']['upper_cap']}`",
                    f"  - slots: {'; '.join(slot_summary)}",
                ]
            )
        )

    sections.append(
        "\n## Menu Rules\n"
        "- Choose session categories from this menu rather than inventing new workout types.\n"
        "- You may adapt exact exercises, duration, and volume conservatively within each template.\n"
        "- If recovery is poor, prefer lower-load templates or reduce variants/sets.\n"
        "- If adding hard HYROX conditioning, reduce strength/accessory volume.\n"
        "- Keep most strength/HYROX sessions under the documented set caps."
    )
    return "\n\n".join(sections)


def _exercise_line(exercise: dict) -> str:
    patterns = ", ".join(exercise.get("patterns", []))
    goals = ", ".join(exercise.get("goals", []))
    return f"- `{exercise['id']}`: {exercise['name']} | patterns: {patterns} | goals: {goals} | fatigue: `{exercise['fatigue_cost']}`"


def format_exercise_selection_guide() -> str:
    libraries = load_workout_libraries()
    catalog = libraries["exercise_catalog"]
    composition_rules = libraries["exercise_composition_rules"]
    preferences = libraries["exercise_preferences"]

    sections = ["## Exercise Selection Guide"]

    sections.append(
        "\n".join(
            [
                "### User Preference Policy",
                "- Use evidence-based movement patterns first.",
                "- Prefer liked exercises when they satisfy the needed pattern.",
                "- Do not restrict the plan only to current favorites.",
                "- Keep main lifts stable across a 4-6 week block when possible.",
            ]
        )
    )

    liked = ", ".join(item["id"] for item in preferences.get("liked", []))
    disliked = ", ".join(item["id"] for item in preferences.get("disliked_or_low_preference", []))
    neutral = ", ".join(item["id"] for item in preferences.get("neutral_or_try", []))
    sections.append(
        "\n".join(
            [
                "### Personal Exercise Bias",
                f"- liked/preferred: {liked}",
                f"- disliked/low preference: {disliked}",
                f"- neutral/try when useful: {neutral}",
            ]
        )
    )

    glute_structure = preferences.get("glute_hypertrophy_preferred_structure", [])
    if glute_structure:
        sections.append(
            "### Preferred Glute Hypertrophy Structure\n"
            + "\n".join(f"- {rule}" for rule in glute_structure)
        )

    session_rules = composition_rules.get("session_rules", {})
    for template_id in [
        "lower_strength_glute",
        "full_body_hyrox_strength",
        "upper_core_prehab",
        "hyrox_station_technique",
        "hyrox_strength_endurance",
    ]:
        rule = session_rules.get(template_id)
        if not rule:
            continue
        sections.append(
            "\n".join(
                [
                    f"### Composition Rule: `{template_id}`",
                    "required_patterns:",
                    *[f"- {item}" for item in rule.get("required_patterns", [])],
                    "recommended_mix:",
                    *[f"- {item}" for item in rule.get("recommended_mix", [])],
                    "avoid:",
                    *[f"- {item}" for item in rule.get("avoid", [])],
                ]
            )
        )

    pattern_groups = {
        "bilateral_squat": "Squat Patterns",
        "hinge": "Hinge Patterns",
        "hip_extension": "Hip Thrust / Bridge Patterns",
        "unilateral_lower": "Unilateral Lower Patterns",
        "glute_isolation": "Glute Isolation",
        "upper_push": "Upper Push",
        "upper_pull": "Upper Pull",
        "carry": "Carries",
        "trunk_control": "Core / Trunk Control",
        "hyrox_lower_station": "HYROX Lower Stations",
        "hyrox_erg": "HYROX Ergs",
        "plyometric": "Plyo Primer Options",
        "lower_limb_prehab": "Prehab / Resilience",
    }
    exercises = catalog.get("exercises", [])
    for pattern, title in pattern_groups.items():
        matching = [
            exercise
            for exercise in exercises
            if pattern in exercise.get("patterns", [])
        ]
        if not matching:
            continue
        sections.append(
            f"### {title}\n"
            + "\n".join(_exercise_line(exercise) for exercise in matching)
        )

    sections.append(
        "\n".join(
            [
                "### Concrete Prescription Rules",
                "- Strength/HYROX session details must list concrete exercises.",
                "- Include sets/reps, distance, or duration for each exercise/block.",
                "- Do not prescribe exact weights unless the user has provided known working weights.",
                "- Include what to cut first if tired.",
                "- If using a hard HYROX block, reduce strength/accessory volume.",
            ]
        )
    )
    return "\n\n".join(sections)


def current_week_start(today: date | None = None) -> str:
    current_day = today or date.today()
    week_start = current_day - timedelta(days=current_day.weekday())
    return week_start.isoformat()


def planning_window_dates(planning_window: str = "next_7_days", today: date | None = None) -> tuple[date, date]:
    current_day = today or date.today()

    if planning_window == "next_7_days":
        start = current_day
    elif planning_window == "next_calendar_week":
        start = current_day - timedelta(days=current_day.weekday()) + timedelta(days=7)
    elif planning_window == "current_week":
        start = current_day - timedelta(days=current_day.weekday())
    else:
        raise ValueError(
            f"Unknown planning window: {planning_window}. "
            f"Expected one of: {', '.join(PLANNING_WINDOW_OPTIONS)}"
        )

    return start, start + timedelta(days=6)


def plan_output_path(start: date, end: date, suffix: str = "") -> Path:
    return Path(f"artifacts/plans/training_plan_{start.isoformat()}_to_{end.isoformat()}{suffix}.md")


def extract_plan_json(response_text: str) -> dict:
    if response_text.lstrip().startswith("{"):
        return json.loads(response_text)
    match = re.search(r"```(?:plan_json|json)\s*(\{.*?\})\s*```", response_text, flags=re.DOTALL)
    if not match:
        raise ValueError("Planner response did not include a fenced plan_json block")
    return json.loads(match.group(1))


def strip_plan_json_block(response_text: str) -> str:
    return re.sub(r"\n?```(?:plan_json|json)\s*\{.*?\}\s*```\s*", "\n", response_text, flags=re.DOTALL).rstrip() + "\n"


def validate_plan_json(plan: dict) -> None:
    required_top_level = {
        "week_start",
        "week_end",
        "focus",
        "main_risk",
        "sessions",
        "load_check",
        "risk_flags",
        "adjustments",
        "rationale",
    }
    missing = required_top_level - set(plan)
    if missing:
        raise ValueError(f"Plan JSON missing fields: {sorted(missing)}")
    if not isinstance(plan["sessions"], list):
        raise ValueError("Plan JSON sessions must be a list")

    required_session_fields = {
        "day",
        "date",
        "session",
        "template_id",
        "type",
        "intensity",
        "duration_min",
        "lower_body_load",
        "exercises",
        "run_format",
        "purpose",
        "fallback",
    }
    for index, session in enumerate(plan["sessions"]):
        missing_session = required_session_fields - set(session)
        if missing_session:
            raise ValueError(f"Plan JSON session {index} missing fields: {sorted(missing_session)}")
        if not isinstance(session["exercises"], list):
            raise ValueError(f"Plan JSON session {index} exercises must be a list")


def valid_template_ids() -> set[str]:
    libraries = load_workout_libraries()
    ids = set(ALLOWED_EXTERNAL_TEMPLATE_IDS)
    ids.update(workout["id"] for workout in libraries["running_workouts"]["workouts"])
    ids.update(template["id"] for template in libraries["strength_hyrox_workouts"]["session_templates"])
    return ids


def validate_plan_json_content(plan: dict) -> None:
    from garmin_training.calendar_requests import CalendarWorkoutRequest

    validate_plan_json(plan)
    start = CalendarWorkoutRequest.require_calendar_date(plan["week_start"])
    end = CalendarWorkoutRequest.require_calendar_date(plan["week_end"])
    if start > end:
        raise ValueError("Plan start date must not follow its end date")

    allowed_template_ids = valid_template_ids()
    for index, session in enumerate(plan["sessions"]):
        scheduled = CalendarWorkoutRequest.require_calendar_date(session["date"])
        if not start <= scheduled <= end:
            raise ValueError(f"Plan JSON session {index} is outside the plan date range")
        if session["day"] != scheduled.strftime("%A"):
            raise ValueError(f"Plan JSON session {index} weekday does not match its date")
        template_id = session["template_id"]
        session_type = session["type"]
        intensity = session["intensity"]
        lower_body_load = session["lower_body_load"]
        duration_min = session["duration_min"]
        exercises = session["exercises"]

        if template_id not in allowed_template_ids:
            raise ValueError(f"Plan JSON session {index} has unknown template_id: {template_id}")
        if session_type not in ALLOWED_SESSION_TYPES:
            raise ValueError(f"Plan JSON session {index} has invalid type: {session_type}")
        if intensity not in ALLOWED_INTENSITIES:
            raise ValueError(f"Plan JSON session {index} has invalid intensity: {intensity}")
        if lower_body_load not in ALLOWED_LOWER_BODY_LOADS:
            raise ValueError(f"Plan JSON session {index} has invalid lower_body_load: {lower_body_load}")
        if duration_min is not None and (isinstance(duration_min, bool) or not isinstance(duration_min, (int, float))
                                         or not math.isfinite(duration_min) or duration_min < 0):
            raise ValueError(f"Plan JSON session {index} duration_min must be finite, nonnegative or null")
        from garmin_training.planning_inputs import validate_workout_details
        validate_workout_details(session)
        if session_type in EXERCISE_REQUIRED_SESSION_TYPES and template_id not in ALLOWED_EXTERNAL_TEMPLATE_IDS and not exercises:
            raise ValueError(f"Plan JSON session {index} must include exercises for {session_type} session")

        for exercise_index, exercise in enumerate(exercises):
            if "name" not in exercise:
                raise ValueError(f"Plan JSON session {index} exercise {exercise_index} missing name")
            if not any(key in exercise for key in ["sets", "reps", "duration", "distance"]):
                raise ValueError(
                    f"Plan JSON session {index} exercise {exercise_index} must include sets/reps, duration, or distance"
                )


def find_latest_plan_json(plans_dir: Path = Path("artifacts/plans")) -> Path:
    plan_paths = sorted(plans_dir.glob("training_plan_*.json"))
    if not plan_paths:
        raise FileNotFoundError(f"No training plan JSON files found in {plans_dir}")
    return plan_paths[-1]


def review_plan_json(plan: dict) -> dict:
    validate_plan_json_content(plan)
    sessions = plan["sessions"]

    type_counts: dict[str, int] = {}
    template_counts: dict[str, int] = {}
    high_load_sessions = []
    hard_sessions = []
    warnings = []
    from garmin_training.scheduling_policy import scheduling_advisories
    warnings.extend(scheduling_advisories(sessions))

    for session in sessions:
        session_type = session["type"]
        template_id = session["template_id"]
        type_counts[session_type] = type_counts.get(session_type, 0) + 1
        template_counts[template_id] = template_counts.get(template_id, 0) + 1

        if session["lower_body_load"] in {"high", "medium_to_high"}:
            high_load_sessions.append(session)
        if session["intensity"] == "hard" or session["lower_body_load"] == "high":
            hard_sessions.append(session)

    if len(high_load_sessions) > 2:
        warnings.append("More than two medium-to-high/high lower-body sessions are planned.")
    if len(hard_sessions) > 4:
        warnings.append("More than four hard or high-load sessions are planned.")
    if type_counts.get("run", 0) == 0:
        warnings.append("No running sessions are planned.")

    for index, session in enumerate(sessions[:-1]):
        next_session = sessions[index + 1]
        if session["lower_body_load"] == "high" and next_session["lower_body_load"] == "high":
            warnings.append(
                f"Back-to-back high lower-body load: {session['date']} and {next_session['date']}."
            )

    return {
        "week_start": plan["week_start"],
        "week_end": plan["week_end"],
        "focus": plan["focus"],
        "main_risk": plan["main_risk"],
        "session_count": len(sessions),
        "type_counts": type_counts,
        "template_counts": template_counts,
        "high_lower_body_sessions": [
            {
                "date": session["date"],
                "template_id": session["template_id"],
                "session": session["session"],
                "lower_body_load": session["lower_body_load"],
            }
            for session in high_load_sessions
        ],
        "hard_or_high_load_sessions": [
            {
                "date": session["date"],
                "template_id": session["template_id"],
                "session": session["session"],
                "intensity": session["intensity"],
                "lower_body_load": session["lower_body_load"],
            }
            for session in hard_sessions
        ],
        "warnings": warnings,
    }


def format_plan_review(review: dict) -> str:
    lines = [
        "# Training Plan Review",
        "",
        f"Week: {review['week_start']} to {review['week_end']}",
        f"Focus: {review['focus']}",
        f"Main risk: {review['main_risk']}",
        f"Sessions: {review['session_count']}",
        "",
        "## Session Types",
    ]

    for session_type, count in sorted(review["type_counts"].items()):
        lines.append(f"- {session_type}: {count}")

    lines.extend(["", "## Templates"])
    for template_id, count in sorted(review["template_counts"].items()):
        lines.append(f"- {template_id}: {count}")

    lines.extend(["", "## High Lower-Body Sessions"])
    if review["high_lower_body_sessions"]:
        for session in review["high_lower_body_sessions"]:
            lines.append(
                f"- {session['date']}: {session['template_id']} ({session['lower_body_load']}) - {session['session']}"
            )
    else:
        lines.append("- None")

    lines.extend(["", "## Warnings"])
    if review["warnings"]:
        for warning in review["warnings"]:
            lines.append(f"- {warning}")
    else:
        lines.append("- None")

    return "\n".join(lines) + "\n"


def review_training_plan(plan_path: Path | None = None) -> dict:
    path = plan_path or find_latest_plan_json()
    plan = json.loads(path.read_text())
    return review_plan_json(plan)


def write_plan_outputs(output: Path, response_text: str | dict) -> tuple[Path, Path]:
    plan_json = extract_plan_json(response_text) if isinstance(response_text, str) else response_text
    validate_plan_json_content(plan_json)

    output.parent.mkdir(parents=True, exist_ok=True)
    json_output = output.with_suffix(".json")
    staged = []
    try:
        for target, content in ((output, render_plan_markdown(plan_json)),
                                (json_output, json.dumps(plan_json, indent=2) + "\n")):
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=output.parent,
                                             prefix=".plan-", delete=False) as temporary:
                staged.append((Path(temporary.name), target))
                temporary.write(content)
        for temporary, target in staged:
            temporary.replace(target)
    finally:
        for temporary, _ in staged:
            temporary.unlink(missing_ok=True)
    return output, json_output


def openai_client() -> OpenAI:
    load_dotenv()
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is missing. Add it to .env or export it in your shell.")
    return OpenAI(api_key=api_key)


def load_recent_feedback_context() -> str:
    from garmin_training.db import create_db_engine, create_session_factory
    from garmin_training.training_feedback import format_recent_feedback_context

    session_factory = create_session_factory(create_db_engine())
    with session_factory() as session:
        return format_recent_feedback_context(session)


def _store_draft_and_export(
    response_text: str | dict, *, planner_metadata: dict, expected_window: tuple[date, date] | None = None,
) -> PlanGenerationResult:
    from garmin_training.db import create_db_engine, create_session_factory
    from garmin_training.planning_lifecycle import create_plan_draft

    plan_json = extract_plan_json(response_text) if isinstance(response_text, str) else response_text
    if expected_window is not None and (
        plan_json["week_start"], plan_json["week_end"]
    ) != tuple(day.isoformat() for day in expected_window):
        raise ValueError("Generated plan must match the requested date range")
    validate_plan_json_content(plan_json)
    markdown = render_plan_markdown(plan_json)
    session_factory = create_session_factory(create_db_engine())
    with session_factory.begin() as session:
        version = create_plan_draft(
            session,
            plan_json,
            rendered_markdown=markdown,
            planner_metadata=planner_metadata,
        )
        plan_id = version.training_plan_id
        version_id = version.id
        version_number = version.version_number
        status = version.status

    return _export_result(plan_json, plan_id, version_id, version_number, status)


def _export_result(payload, plan_id, version_id, version_number, status):
    output = plan_output_path(date.fromisoformat(payload["week_start"]),
                              date.fromisoformat(payload["week_end"]), suffix=f"_v{version_number}")
    try:
        markdown_path, json_path = write_plan_outputs(output, payload)
    except OSError:
        return PlanGenerationResult(plan_id, version_id, version_number, status, None, None,
                                    "Draft saved. File export failed; retry exports without generating another plan.")
    return PlanGenerationResult(plan_id, version_id, version_number, status, markdown_path, json_path)


def retry_plan_exports(version_id):
    """Rebuild files from the database without another generation or database write."""
    from garmin_training.db import create_db_engine, create_session_factory
    from garmin_training.planning_lifecycle import get_plan_version, plan_version_to_json
    with create_session_factory(create_db_engine())() as session:
        version = get_plan_version(session, version_id)
        return _export_result(plan_version_to_json(version), version.training_plan_id, version.id,
                              version.version_number, version.status)


def _generate_plan(snapshot, feedback=None, *, draft_context=None):
    """One model call, one editable JSON response, one deterministic assembly."""
    contract = PlanOutput(snapshot)
    client = openai_client()
    model = os.getenv("OPENAI_MODEL", "gpt-6-luna")
    response = client.responses.create(
        model=model, text={"format": contract.response_format}, instructions=PLANNER_INSTRUCTIONS,
        input=(f"Planning context:\n{load_planning_context()}\n\n"
               f"{contract.context()}\n\n"
               f"Candidate workout menu:\n{format_workout_menu()}\n\n"
               f"Exercise selection guide:\n{format_exercise_selection_guide()}\n\n"
               + (f"Current draft week (JSON):\n{json.dumps(draft_context)}\n"
                  "Replan the WHOLE editable week. Move, replace, add or remove generated sessions as needed. "
                  "Keep fixed requests, past/protected work and exact targets unchanged.\n" if draft_context else "")
               + (f"User feedback:\n{feedback}" if feedback else
                  "Create a complete week: fill fixed requests and schedule the remaining target demand on suitable dates.")),
    )
    if getattr(response, "status", "completed") != "completed":
        raise ValueError("The model did not finish the plan. No proposal was saved; try again.")
    if not response.output_text.strip():
        raise ValueError("The model returned no plan. No proposal was saved.")
    return contract.assemble(extract_plan_json(response.output_text)), model


def generate_training_plan(planning_window: str = "next_7_days", *, week_start: date | None = None) -> PlanGenerationResult:
    from garmin_training.calendar_requests import CalendarWorkoutRequest
    from garmin_training.db import create_db_engine, create_session_factory
    from garmin_training.planning_inputs import load_input_snapshot, check_input_feasibility

    if week_start is not None:
        start = CalendarWorkoutRequest.require_monday(CalendarWorkoutRequest.require_calendar_date(week_start))
        end = start + timedelta(days=6)
    else:
        start, end = planning_window_dates(planning_window)
    session_factory = create_session_factory(create_db_engine())
    with session_factory() as session:
        snapshot = load_input_snapshot(session, start, end)
        check_input_feasibility(session, snapshot)
    payload, model = _generate_plan(snapshot)
    return _store_draft_and_export(
        payload, planner_metadata={"model": model, "operation": "generate", "input_snapshot": snapshot,
                                   "manual_removed": snapshot["manual_removed"]},
        expected_window=(start, end),
    )


def revise_draft_plan(draft_id: UUID, feedback: str) -> PlanGenerationResult:
    """One whole-week planning call against a still-current immutable snapshot."""
    from garmin_training.db import create_db_engine, create_session_factory
    from garmin_training.planning_inputs import ensure_snapshot_current, check_input_feasibility
    from garmin_training.planning_lifecycle import get_plan_version, plan_version_to_json, replace_plan_draft
    if not feedback.strip():
        raise ValueError('Describe what should change in the draft week.')
    factory = create_session_factory(create_db_engine())
    with factory() as session:
        draft = get_plan_version(session, draft_id)
        if draft.status != 'draft':
            raise ValueError('Only an unaccepted draft can be revised as a whole week.')
        if draft.planner_metadata.get('revision_scope'):
            raise ValueError('This is a targeted revision. Discard it to request another session change.')
        snapshot = draft.planner_metadata.get('input_snapshot')
        if not snapshot:
            raise ValueError('This draft has no input snapshot. Generate a fresh proposal.')
        ensure_snapshot_current(session, snapshot)
        check_input_feasibility(session, snapshot)
        context = plan_version_to_json(draft)
        for item, stored in zip(context['sessions'], sorted(draft.sessions,
                key=lambda s: (s.scheduled_date, s.scheduled_time or time.min))):
            item['source_session_id'] = str(stored.supersedes_session_id) if stored.supersedes_session_id else None
    payload, model = _generate_plan(snapshot, feedback, draft_context=context)
    with factory.begin() as session:
        version = replace_plan_draft(session, draft_id, payload, rendered_markdown=render_plan_markdown(payload),
            planner_metadata={'operation': 'revise_draft', 'model': model, 'input_snapshot': snapshot,
                              'manual_removed': snapshot['manual_removed'], 'feedback': feedback.strip()})
        result = (version.training_plan_id, version.id, version.version_number, version.status)
    return _export_result(payload, *result)


def revise_accepted_session(session_id: UUID, feedback: str) -> PlanGenerationResult:
    """Return a reviewable targeted draft; never automatically restructure a week."""
    from garmin_training.db import create_db_engine, create_session_factory
    from garmin_training.db.models import PlannedSession, PlanVersion
    from sqlalchemy import select
    from garmin_training.planning_inputs import load_input_snapshot
    from garmin_training.planning_lifecycle import plan_version_to_json, get_plan_version
    from garmin_training.planner_output import TargetedOutput
    if not feedback.strip():
        raise ValueError('Describe the change for this session.')
    factory = create_session_factory(create_db_engine())
    with factory() as session:
        selected = session.get(PlannedSession, session_id)
        if selected is None or selected.plan_version.status != 'accepted':
            raise ValueError('The accepted session changed. Reopen its current card.')
        current = get_plan_version(session, selected.plan_version_id)
        if session.scalar(select(PlanVersion.id).where(PlanVersion.training_plan_id == current.training_plan_id,
                                                       PlanVersion.status == 'draft').limit(1)):
            raise ValueError('Review or discard the existing draft for this week before requesting another session revision.')
        snapshot = load_input_snapshot(session, current.training_plan.start_date, current.training_plan.end_date)
        contract = TargetedOutput(snapshot, plan_version_to_json(current), session_id)
    model = os.getenv('OPENAI_MODEL', 'gpt-6-luna')
    response = openai_client().responses.create(model=model, text={'format': contract.response_format},
        instructions=PLANNER_INSTRUCTIONS,
        input=('Revise ONLY the selected accepted session on its current date. Unrelated sessions are copied unchanged. '
               'Fixed calendar fields remain authoritative. Keep exact weekly targets and use a compatible prescription. '
               'Do not claim the whole week was replanned.\n'
               f'Targeted context (JSON):\n{contract.context()}\n'
               f'Workout menu:\n{format_workout_menu()}\nExercise preferences:\n{format_exercise_selection_guide()}\n'
               f'User feedback:\n{feedback.strip()}'))
    if getattr(response, 'status', 'completed') != 'completed' or not response.output_text.strip():
        raise ValueError('The model did not finish the targeted revision. No draft was saved.')
    payload = contract.assemble(extract_plan_json(response.output_text))
    return _store_draft_and_export(payload, planner_metadata={
        'operation': 'revise_session', 'model': model, 'input_snapshot': snapshot,
        'from_version_id': snapshot['base_version_id'], 'revision_scope': contract.scope,
        'feedback': feedback.strip(), 'manual_removed': snapshot['manual_removed']})


def revise_training_plan(feedback: str) -> PlanGenerationResult:
    """Legacy whole-accepted-week entry point retained for CLI compatibility.

    Training UI uses revise_draft_plan or revise_accepted_session instead.
    """
    from garmin_training.planning_inputs import load_input_snapshot, check_input_feasibility
    from garmin_training.db import create_db_engine, create_session_factory
    from garmin_training.planning_lifecycle import (
        accepted_version,
        attach_revision_draft,
        fail_revision_request,
        get_active_plan,
        request_revision,
    )
    from garmin_training.training_feedback import (
        latest_recovery_checkin,
    )

    session_factory = create_session_factory(create_db_engine())
    with session_factory.begin() as session:
        plan = get_active_plan(session)
        if plan is None:
            raise ValueError("No active training plan exists to revise")
        current = accepted_version(plan)
        if current is None:
            raise ValueError("The active training plan has no accepted version")
        snapshot = load_input_snapshot(session, plan.start_date, plan.end_date)
        check_input_feasibility(session, snapshot)
        revision = request_revision(
            session,
            plan.id,
            feedback,
            recovery_checkin=latest_recovery_checkin(session),
        )
        revision_id = revision.id
    try:
        plan_json, model = _generate_plan(snapshot, feedback=feedback)
        markdown = render_plan_markdown(plan_json)
        with session_factory.begin() as session:
            version = attach_revision_draft(
                session,
                revision_id,
                plan_json,
                rendered_markdown=markdown,
                planner_metadata={
                    "model": model,
                    "operation": "revise",
                    "revision_request_id": str(revision_id),
                    "input_snapshot": snapshot,
                    "manual_removed": snapshot["manual_removed"],
                },
            )
            plan_id = version.training_plan_id
            version_id = version.id
            version_number = version.version_number
            status = version.status
    except Exception as error:
        with session_factory.begin() as session:
            fail_revision_request(session, revision_id, str(error))
        raise

    return _export_result(plan_json, plan_id, version_id, version_number, status)
