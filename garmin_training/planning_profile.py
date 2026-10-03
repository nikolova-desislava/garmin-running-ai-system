"""Frozen personal inputs and narrow catalog checks; no imported history or LLM."""

from datetime import date, timedelta
from pathlib import Path
import re

from garmin_training.training_profile import get_training_profile
from garmin_training.workout_library import load_exercise_catalog


LEGACY_PROFILE_PATHS = tuple(Path("knowledge/personal_profile") / name for name in (
    "preferences.md", "constraints.md", "exercise_preferences.yaml"))
PROFILE_POLICY = (
    "Saved profile answers are self-reported and override conflicting legacy personal context. "
    "Mileage/frequency and race benchmarks describe a starting point, NOT future targets or measured capacity. "
    "Do not derive training paces from the benchmark in this version; use effort guidance. "
    "Unknown is not zero. Do not invent past performance, working weights or medical clearance. "
    "Respect explicit equipment exceptions, exclusions and active limitations. Preferred/avoided exercises, "
    "usual weekdays and session length are preferences, not calendar locks. Recurring classes are materialized "
    "as dated calendar requests by the application. Use those requests; never add extra occurrences from templates. Cleared limitations are historical. "
    "Goals, exact weekly targets, fixed calendar details and protected workouts retain authority. "
    "Legacy counts/rest definitions cannot override current counting rules; dance is not Rest/Recovery. "
    "If a limitation or preference is ambiguous and materially affects a prescription, request clarification."
)


def legacy_personal_context():
    return [{"source": str(path), "text": path.read_text()} for path in LEGACY_PROFILE_PATHS if path.exists()]


def normalized_name(value):
    return re.sub(r"[^a-z0-9]+", " ", value.casefold()).strip()


def profile_constraints(profile):
    """Only catalog identities/names/patterns are mapped, never guessed prose."""
    exercises = load_exercise_catalog()["exercises"]
    blocked, unresolved = set(), []
    for value in profile.get("excluded_movements", []):
        key = normalized_name(value)
        matches = [e for e in exercises if key in {
            normalized_name(e['id']), normalized_name(e['name']),
            *(normalized_name(p) for p in e.get('patterns', []))}]
        if not matches:
            unresolved.append(value)
        for exercise in matches:
            blocked.update((exercise['id'], exercise['name']))
    # These catalog stations necessarily require this equipment. Other catalog
    # equipment lists include alternatives; never treat every entry as required.
    stations = {'sled': 'sled_push_pull', 'ski_erg': 'ski_erg',
                'rower': 'row_erg', 'wall_ball': 'wall_balls'}
    for equipment in profile.get('unavailable_equipment', []):
        for exercise in exercises:
            if exercise['id'] == stations.get(equipment):
                blocked.update((exercise['id'], exercise['name']))
    return {"blocked_exercise_names": sorted(blocked), "unresolved_exclusions": unresolved,
            "unavailable_equipment": profile.get('unavailable_equipment', [])}


def load_planning_profile(session, *, as_of: date):
    saved = get_training_profile(session)
    profile = saved.profile.model_dump(mode='json') if saved else None
    findings = []
    if profile is None:
        findings.append('Training profile has not been saved; personal baseline is unknown.')
    else:
        if not profile['mileage']:
            findings.append('Recent average running distance is unknown.')
        for key, field in (('mileage', 'period_end'), ('recent_run_frequency', 'period_end'),
                           ('longest_run', 'performed_on'), ('running_benchmark', 'as_of')):
            report = profile.get(key)
            if report and date.fromisoformat(report[field]) > as_of:
                profile[key] = None
                findings.append(f'{key}: reported after the context cutoff; unavailable for this proposal.')
            elif report and date.fromisoformat(report[field]) < as_of - timedelta(days=28):
                findings.append(f'{key}: more than four weeks old; confirm currency before relying on it.')
    legacy = [] if profile and profile['legacy_preferences_reviewed'] else legacy_personal_context()
    return {'version': 1, 'revision': saved.revision if saved else None, 'profile': profile,
            'legacy_fallback': legacy, 'findings': findings, 'instructions': PROFILE_POLICY,
            'constraints': profile_constraints(profile or {})}


def validate_profile_exercises(items, context):
    """Check generated/edited prescriptions only; historical work stays intact."""
    constraints = (context or {}).get('constraints', {})
    blocked = {normalized_name(n) for n in constraints.get('blocked_exercise_names', [])}
    tokens = {'sled': ('sled',), 'ski_erg': ('ski erg', 'skierg'),
              'rower': ('row erg', 'rowerg', 'rowing machine', 'rower'),
              'wall_ball': ('wall ball', 'wall balls'), 'sandbag': ('sandbag',),
              'free_weights': ('barbell', 'dumbbell', 'dumbbells', 'kettlebell', 'kettlebells'),
              'machines': ('machine',)}
    unavailable = constraints.get('unavailable_equipment', [])
    for item in items:
        for exercise in item.get('exercises', []):
            name = normalized_name(exercise['name'])
            if name in blocked:
                raise ValueError(f"Profile excludes {exercise['name']}; choose an allowed exercise.")
            for equipment in unavailable:
                if any(f' {token} ' in f' {name} ' for token in tokens[equipment]):
                    raise ValueError(f"{exercise['name']} requires explicitly unavailable equipment: {equipment}.")


def check_profile_ready(snapshot):
    unresolved = snapshot.get('planning_profile', {}).get('constraints', {}).get('unresolved_exclusions', [])
    if unresolved:
        raise ValueError('Clarify excluded movements in Training setup using catalog exercise names or movement patterns: '
                         + ', '.join(unresolved))
