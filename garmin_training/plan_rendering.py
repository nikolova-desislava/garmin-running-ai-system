"""Render the saved plan once; no model call or generated second prescription."""
import json


def _text(value):
    return 'Unspecified' if value is None else json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else str(value)


def _cell(value):
    return _text(value).replace('|', r'\|').replace('\r', '').replace('\n', '<br>')


def render_plan_markdown(plan):
    items = sorted(plan['sessions'], key=lambda s: (s['date'], s.get('scheduled_time') or ''))
    lines = ['# Weekly Training Plan', '', f"{plan['week_start']} to {plan['week_end']}", '',
             '## Summary', f"- Focus: {plan['focus']}", f"- Main risk: {plan['main_risk']}", '',
             '## Weekly Schedule', '', '| Day | Session | Type | Intensity | Duration | Notes |',
             '| --- | --- | --- | --- | --- | --- |']
    for item in items:
        duration = f"{item['duration_min']:g} min" if item['duration_min'] is not None else 'Unspecified'
        kind = 'Rest/Recovery' if item['type'] in {'rest', 'recovery'} else item['type']
        lines.append('| ' + ' | '.join(_cell(v) for v in (f"{item['day']} {item['date']}", item['session'],
                     kind, item['intensity'], duration, item['purpose'])) + ' |')
    if not items:
        lines.append('No workouts scheduled.')
    lines.extend(['', '## Session Details'])
    for item in items:
        lines.extend(['', f"### {item['date']} ({item['day']}) — {item['session']}",
                      f"- Purpose / evidence basis: {item['purpose']}", f"- Lower-body load: {item['lower_body_load']}"])
        if item.get('scheduled_time'):
            lines.append(f"- Saved time: {item['scheduled_time']}")
        for key, value in (item.get('workout') or {}).items():
            if value is None or key in {'activity_type', 'intensity'}:
                continue
            label = {'distance_km': 'Total distance', 'duration_min': 'Duration', 'subtype': 'Style'}.get(key, key.capitalize())
            text = f'{value:g} km' if key == 'distance_km' else f'{value:g} min' if key == 'duration_min' else _text(value)
            lines.append(f'- {label}: {text}')
        if item.get('run_format'):
            lines.append(f"- Run format: {item['run_format']}")
        for exercise in item['exercises']:
            lines.append('- ' + '; '.join(f"{key.replace('_', ' ').capitalize()}: {_text(value)}"
                                         for key, value in exercise.items() if value is not None))
        lines.append(f"- Fallback: {item['fallback']}")
    for key in ('load_check', 'risk_flags', 'adjustments'):
        lines.extend(['', '## ' + key.replace('_', ' ').title()])
        value = plan[key]
        if isinstance(value, dict):
            lines.extend(f"- {k.replace('_', ' ').capitalize()}: {_text(v)}" for k, v in value.items())
        else:
            lines.append(_text(value))
    return '\n'.join([*lines, '', '## Rationale', _text(plan['rationale']), ''])
