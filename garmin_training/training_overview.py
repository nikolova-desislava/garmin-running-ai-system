"""Descriptive aggregates of saved recordings, independent of planned training."""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from collections import defaultdict
from sqlalchemy import select
from garmin_training.db.models import ImportedActivity

RUNNING = {'running', 'trail_running', 'treadmill_running', 'track_running', 'indoor_running', 'ultra_run', 'virtual_run'}


def totals(rows):
    times = [r.get('timer_s') for r in rows if r.get('timer_s') is not None]
    runs = [r for r in rows if r['sport'] in RUNNING]
    distances = [r['distance_m'] for r in runs if r.get('distance_m') is not None]
    return dict(sessions=len(rows), active_days=len({r['activity_date'] for r in rows}),
                time_s=sum(times) if times else (0 if not rows else None), time_known=len(times),
                running_km=sum(distances) / 1000 if distances else (0 if not runs else None),
                runs=len(runs), distance_known=len(distances))


def overview(session, *, start=None, end=None, sport='', today=None):
    today = today or datetime.now(ZoneInfo('Europe/Sofia')).date()
    monday = today - timedelta(days=today.weekday())
    start = start or monday - timedelta(days=28)
    end = end or monday - timedelta(days=1)
    if start > end:
        raise ValueError('Start date must be before end date')
    if (end - start).days > 366 * 5:
        raise ValueError('Choose a period of five years or less')
    days = (end - start).days + 1
    previous_start, previous_end = start - timedelta(days=days), start - timedelta(days=1)
    query = select(ImportedActivity).where(ImportedActivity.activity_date >= previous_start,
        ImportedActivity.activity_date <= end).order_by(ImportedActivity.activity_date.desc(), ImportedActivity.identity)
    if sport == 'running':
        query = query.where(ImportedActivity.sport.in_(RUNNING))
    elif sport:
        query = query.where(ImportedActivity.sport == sport)
    all_rows = [dict(r.content, id=str(r.id)) for r in session.scalars(query)]
    current = [r for r in all_rows if r['activity_date'] >= start.isoformat()]
    previous = [r for r in all_rows if r['activity_date'] < start.isoformat()]
    by_sport = defaultdict(list)
    by_week = defaultdict(list)
    for r in current:
        by_sport[r['sport']].append(r)
        d = date.fromisoformat(r['activity_date'])
        by_week[d - timedelta(days=d.weekday())].append(r)
    weeks = []
    cursor = start - timedelta(days=start.weekday())
    while cursor <= end:
        rows = by_week[cursor]
        groups = defaultdict(list)
        for r in rows:
            groups[r['sport']].append(r)
        weeks.append(dict(start=cursor, partial=cursor < start or cursor + timedelta(days=6) > end,
                          **totals(rows), sports={s: totals(rs) for s, rs in sorted(groups.items())}))
        cursor += timedelta(days=7)
    sports = sorted(set(session.scalars(select(ImportedActivity.sport).distinct())))
    summary = totals(current)
    mix = [dict(sport=s, **totals(rs)) for s, rs in sorted(by_sport.items())]
    recap = [f"You recorded training on {summary['active_days']} of {days} days."]
    if current:
        recap.append(f"{summary['sessions']} recorded sessions across {len(mix)} activity types.")
    runs = [r for r in current if r['sport'] in RUNNING and r.get('distance_m') is not None]
    if runs:
        longest = max(runs, key=lambda r: r['distance_m'])
        recap.append(f"Longest recorded run: {longest['distance_m'] / 1000:.2f} km on {longest['activity_date']}.")
    return dict(start=start, end=end, days=days, previous_start=previous_start, previous_end=previous_end,
                summary=summary, previous=totals(previous), weeks=weeks, mix=mix, sports=sports,
                activities=current, recap=recap)
