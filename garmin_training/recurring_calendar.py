"""Apply saved recurring commitments before loading read-only calendar projections.

Callers own transactions. No completion inference, fuzzy linking, target changes,
accepted-plan rewrites or LLM calls. Individual edits/deletions are durable exceptions.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from uuid import UUID

from sqlalchemy import select, update

from garmin_training.calendar_requests import CalendarWorkoutRequest
from garmin_training.calendar_request_service import create_workout_request, _WORKOUT_FIELDS
from garmin_training.calendar_completion import request_completion_dates
from garmin_training.db.models import (
    CalendarWorkoutRequest as RequestRow, RecurringCalendarOccurrence as Occurrence,
    TrainingProfile as ProfileRow, PlannedSession, PlanVersion,
)
from garmin_training.training_profile import TrainingProfile, save_training_profile
from garmin_training.weekly_targets import week_start_for


def mark_occurrence_exception(session, request_id, *, deleted=False):
    values = {"overridden": True}
    if deleted:
        values["request_id"] = None
    session.execute(update(Occurrence).where(Occurrence.request_id == request_id).values(**values))


@dataclass(frozen=True)
class RecurringOccurrenceReference:
    template_id: UUID
    name: str


def recurring_occurrences(session, request_ids):
    """Return explicit series ownership for materialized calendar requests."""
    if not request_ids:
        return {}
    return {
        row.request_id: RecurringOccurrenceReference(
            template_id=row.template_id,
            name=row.template["name"],
        )
        for row in session.scalars(
            select(Occurrence).where(Occurrence.request_id.in_(request_ids))
        )
    }


def recurring_names(session, request_ids):
    return {
        request_id: reference.name
        for request_id, reference in recurring_occurrences(session, request_ids).items()
    }


def sync_recurring_week(session, week_start, *, as_of=None):
    """Idempotently populate a current/future week; return notices for frozen work.

Current-week past dates are scheduled commitments, never attendance. Historical
weeks are not backfilled. Completed, past and individually edited occurrences
retain their saved details. Upcoming untouched requests follow template changes;
series removal also removes their accepted prescriptions through plan versioning.
"""
    today = as_of or date.today()
    start = CalendarWorkoutRequest.require_monday(CalendarWorkoutRequest.require_calendar_date(week_start))
    if start < week_start_for(today):
        return []
    # Serialize materialization against other week opens and revision-checked saves.
    saved = session.scalar(select(ProfileRow).where(ProfileRow.id == 1).with_for_update()
                           .execution_options(populate_existing=True))
    if saved is None:
        return []
    profile = TrainingProfile.model_validate(saved.content)
    desired = {}
    for template in profile.commitments:
        day = start + timedelta(days=template.weekday)
        if template.starts_on <= day and (template.ends_on is None or day <= template.ends_on):
            desired[template.id] = (template, day)
    existing = {row.template_id: row for row in session.scalars(
        select(Occurrence).where(Occurrence.week_start == start).execution_options(populate_existing=True))}
    notices = []
    for identity in existing.keys() | desired.keys():
        occurrence = existing.get(identity)
        proposed = desired.get(identity)
        if occurrence and occurrence.overridden:
            continue
        request = session.scalar(select(RequestRow).where(RequestRow.id == occurrence.request_id)
                                 .with_for_update().execution_options(populate_existing=True)) if occurrence and occurrence.request_id else None
        if request:
            same = proposed and occurrence.template == proposed[0].model_dump(mode='json')
            if same:
                continue
            linked = list(session.scalars(select(PlannedSession).join(PlanVersion).where(
                PlannedSession.calendar_request_id == request.id, PlanVersion.status == 'accepted')))
            completed = request_completion_dates(session, [request.id])
            if proposed is None and linked and not completed and request.request_date >= today:
                if len(linked) > 1:
                    notices.append(
                        f"{occurrence.template['name']} on {request.request_date} was kept: "
                        "it belongs to overlapping accepted plans and must be changed on its calendar card."
                    )
                    continue
                from garmin_training.manual_planning import change_accepted_workout

                change_accepted_workout(session, linked[0].id, delete=True, as_of=today)
                notices.append(
                    f"Removed {occurrence.template['name']} on {request.request_date} "
                    "from the accepted plan and calendar."
                )
                continue
            if linked or completed or request.request_date < today:
                notices.append(f"{occurrence.template['name']} on {request.request_date} was kept: "
                               "past, completed or accepted occurrences must be changed on their calendar card.")
                continue
            if proposed is None:
                occurrence.request_id = None
                session.flush()
                session.delete(request)
                continue
        if proposed is None:
            continue
        template, day = proposed
        # Editing an existing series must not move an upcoming occurrence into the past.
        if occurrence and day < today:
            continue
        if occurrence is None:
            occurrence = Occurrence(template_id=identity, week_start=start,
                                    template=template.model_dump(mode='json'), overridden=False)
            session.add(occurrence)
        if request is None:
            record = create_workout_request(session, {
                'week_start': start, 'request_date': day, 'workout': template.workout.model_dump()})
            occurrence.request_id = record.id
        else:
            request.request_date = day
            details = template.workout.model_dump()
            for field in _WORKOUT_FIELDS:
                setattr(request, field, details.get(field))
        occurrence.template = template.model_dump(mode='json')
    session.flush()
    return notices


def sync_recurring_range(session, start, end, *, as_of=None):
    notices = []
    monday = week_start_for(start)
    while monday <= end:
        notices.extend(sync_recurring_week(session, monday, as_of=as_of))
        monday += timedelta(days=7)
    return notices


def save_profile_and_sync_calendar(session, profile, *, expected_revision, week_start, as_of=None):
    """Save setup and reconcile the selected/already-opened future weeks atomically."""
    today = as_of or date.today()
    saved = save_training_profile(session, profile, expected_revision=expected_revision, as_of=today)
    weeks = set(session.scalars(select(Occurrence.week_start).where(Occurrence.week_start >= week_start_for(today))))
    weeks.add(week_start)
    notices = []
    for monday in sorted(weeks):
        notices.extend(sync_recurring_week(session, monday, as_of=today))
    return saved, notices
