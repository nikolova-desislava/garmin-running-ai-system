"""Scheduling demand and same-day policy, independent of model output and storage."""

from datetime import date, timedelta
from collections import Counter, defaultdict

POLICY_VERSION = 'generated-two-a-day-v1'
MAX_TRAINING_SESSIONS = 2


def remaining_capacity(existing_count, *, multiple=True):
    """Fixed/factual overload is preserved, but never authorizes additions."""
    return max(0, (MAX_TRAINING_SESSIONS if multiple else 1) - existing_count)


def validate_same_day(entries):
    """Entries are (date, category, authoritative). Never remove fixed facts.

    A generated session cannot duplicate a category already on that date,
    including a fixed session. More than two fixed sessions are allowed as-is.
    Rest always excludes proposed training; historical facts are not rewritten.
    """
    grouped = defaultdict(list)
    for day, category, fixed in entries:
        grouped[day].append((category, fixed))
    for day, values in grouped.items():
        training = [(kind, fixed) for kind, fixed in values if kind != 'recovery']
        generated = [kind for kind, fixed in training if not fixed]
        if training and any(kind == 'recovery' for kind, _ in values):
            raise ValueError(f'{day}: Rest/Recovery cannot share a date with training. Move training or choose another rest date.')
        if generated and len(training) > MAX_TRAINING_SESSIONS:
            raise ValueError(f'{day}: generated scheduling allows at most two training sessions per date. Move a generated session.')
        counts = Counter(kind for kind, _ in training)
        for kind in generated:
            if counts[kind] > 1:
                raise ValueError(f'{day}: multiple workouts of the same {kind} category are not allowed for generated sessions. Choose a different date or activity.')


def scheduling_advisories(items):
    """Heuristics for review, not universal physiological constraints."""
    warnings = []
    demanding = sorted([item for item in items if item['intensity'] == 'hard' or
                        item['lower_body_load'] in {'high', 'medium_to_high'}], key=lambda i: i['date'])
    for first, second in zip(demanding, demanding[1:]):
        gap = (date.fromisoformat(second['date']) - date.fromisoformat(first['date'])).days
        if gap == 0:
            warnings.append(f"{first['date']}: two demanding sessions may compete for recovery; consider an easier pairing.")
        elif gap == 1 and all(i['lower_body_load'] in {'high', 'medium_to_high'} for i in (first, second)):
            warnings.append(f"{first['date']} / {second['date']}: consecutive demanding lower-body days; review spacing.")
    return warnings


def planning_demand(snapshot):
    """Exact remaining category days after authoritative commitments and facts.

    Editable accepted sessions are context, not commitments: the planner can
    replace or move them. This is demand, never synthetic calendar input.
    """
    from garmin_training.planning_inputs import TYPE_CATEGORY, prescription_is_protected
    from garmin_training.weekly_validation import COUNTED

    requests = {r['id']: r for w in snapshot['weeks'] for r in w['requests']}
    result = []
    for week in snapshot['weeks']:
        start = date.fromisoformat(week['targets']['week_start'])
        end = start + timedelta(days=6)
        dates = {kind: set() for kind in (*COUNTED, 'other', 'unknown')}
        for fact in week['performed']:
            dates[fact['category']].add(fact['performed_date'])
        for request in week['requests']:
            dates[request['workout']['activity_type']].add(request['request_date'])
        outlook = snapshot.get('running_outlook') or {}
        for item in outlook.get('actionable_sessions', []):
            if start.isoformat() <= item['date'] <= end.isoformat():
                dates[TYPE_CATEGORY[item['type']]].add(item['date'])
        for record in snapshot['accepted_sessions']:
            item = record['prescription']
            if (prescription_is_protected(record, requests)
                    and record['outcome'] not in {'completed', 'modified', 'skipped'}
                    and snapshot['as_of'] <= item['date']
                    and start.isoformat() <= item['date'] <= end.isoformat()):
                dates[TYPE_CATEGORY[item['type']]].add(item['date'])
        dates['recovery'] -= set().union(*(days for kind, days in dates.items() if kind != 'recovery'))
        result.append({'week_start': start.isoformat(), 'remaining_days': {
            kind: None if week['targets'][f'{kind}_days'] is None else
            max(0, week['targets'][f'{kind}_days'] - len(dates[kind])) for kind in COUNTED}})
    return result
