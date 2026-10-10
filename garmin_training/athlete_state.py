"""Read-only, source-qualified athlete state for future outlook planning.

The projection deliberately uses only records already stored by the application.
It does not reconstruct an historical "as known" database view: profile and goal
records are their current revisions, while dated observations are bounded by the
explicit cutoff. Local workout dates and UTC recovery-day boundaries stay distinct.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from garmin_training.calendar_requests import CalendarWorkoutRequest
from garmin_training.db.models import (
    CalendarWorkoutRequest as CalendarRequestRow,
    PlanVersion,
    PlannedSession,
    RecurringCalendarOccurrence,
    SessionOutcome,
)
from garmin_training.goals import list_goals
from garmin_training.planning_domain import Goal
from garmin_training.training_feedback import get_recent_checkins
from garmin_training.training_profile import (
    Familiarity,
    Limitation,
    SavedTrainingProfile,
    get_training_profile,
)


HISTORY_DAYS = 28
RECOVERY_DAYS = 14
DERIVATION_VERSION = "athlete-state-v1"

NonEmptyText = Annotated[str, Field(strict=True, min_length=1)]
FiniteNonNegative = Annotated[float, Field(strict=True, ge=0, allow_inf_nan=False)]
SourceKind = Literal[
    "training_profile",
    "training_goal",
    "session_outcome",
    "planned_session",
    "calendar_request",
    "recovery_checkin",
    "recurring_template",
]


class AthleteStateContract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class DateWindow(AthleteStateContract):
    """Inclusive dates with an explicit boundary convention."""

    start_date: date
    end_date: date
    boundary: Literal["local_calendar_date", "utc_calendar_day"]

    @field_validator("start_date", "end_date", mode="before")
    @classmethod
    def date_only(cls, value):
        return CalendarWorkoutRequest.require_calendar_date(value)

    @model_validator(mode="after")
    def ordered(self):
        if self.start_date > self.end_date:
            raise ValueError("Observation window start must not follow its end")
        return self


class SourceReference(AthleteStateContract):
    """Stable provenance without claiming a historical database revision."""

    kind: SourceKind
    source_id: NonEmptyText
    revision: Annotated[int, Field(strict=True, gt=0)] | None = None
    record_semantics: Literal[
        "current_revision",
        "immutable_record",
        "current_record_with_dated_observation",
    ]


class MissingDataIndicator(AthleteStateContract):
    code: NonEmptyText
    scope: Literal["profile", "goals", "history", "recovery", "commitments", "capability"]
    status: Literal["missing", "unavailable", "partial", "stale", "ambiguous"]
    message: NonEmptyText


class DataConflict(AthleteStateContract):
    code: NonEmptyText
    message: NonEmptyText
    source_refs: tuple[SourceReference, ...]


class DeclaredObservation(AthleteStateContract):
    """A user-declared starting point, never an observed training total."""

    metric: Literal["average_run_distance_per_week", "recent_runs_per_week", "longest_recent_run"]
    value: FiniteNonNegative
    unit: Literal["km_per_week", "sessions_per_week", "km"]
    period: DateWindow | None = None
    observed_on: date | None = None
    period_start_known: bool = True
    source: SourceReference

    @field_validator("observed_on", mode="before")
    @classmethod
    def date_only(cls, value):
        return None if value is None else CalendarWorkoutRequest.require_calendar_date(value)

    @model_validator(mode="after")
    def has_date_basis(self):
        if (self.period is None) == (self.observed_on is None):
            raise ValueError("Declared observations require either a period or an observation date")
        return self


class CapabilityObservation(AthleteStateContract):
    """A dated self-report relevant to capability, separate from goals and doses."""

    kind: Literal["actual_benchmark", "estimated_benchmark"]
    distance: Literal["5k", "10k", "half_marathon", "marathon"]
    elapsed_seconds: Annotated[int, Field(strict=True, gt=0)]
    observed_on: date
    source: SourceReference

    @field_validator("observed_on", mode="before")
    @classmethod
    def date_only(cls, value):
        return CalendarWorkoutRequest.require_calendar_date(value)


class ProfileState(AthleteStateContract):
    """Undated current preferences plus limitations active at the cutoff."""

    source: SourceReference
    gym_access: str | None = None
    unavailable_equipment: tuple[str, ...] = ()
    familiarity: Familiarity = Field(default_factory=Familiarity)
    preferred_exercises: tuple[str, ...] = ()
    avoided_exercises: tuple[str, ...] = ()
    excluded_movements: tuple[str, ...] = ()
    dance_styles: tuple[str, ...] = ()
    dance_demands: tuple[str, ...] | None = None
    available_weekdays: tuple[int, ...] | None = None
    preferred_session_minutes: int | None = None
    additional_preferences: str = ""
    active_limitations: tuple[Limitation, ...] = ()


class PrescribedContext(AthleteStateContract):
    """Requested/accepted dose context; none of these fields are actual metrics."""

    source_kind: Literal["accepted_session", "calendar_request", "recurring_template"]
    activity_type: str
    subtype: str | None = None
    intensity: str | None = None
    duration_min: FiniteNonNegative | None = None
    distance_km: FiniteNonNegative | None = None
    pace_min_per_km: FiniteNonNegative | None = None


class ActualMetrics(AthleteStateContract):
    """Only fields explicitly recorded as actual or perceived execution."""

    duration_min: FiniteNonNegative | None = None
    distance_km: FiniteNonNegative | None = None
    pace_min_per_km: FiniteNonNegative | None = None
    interval_details: str | None = None
    difficulty: Literal["easier", "as_expected", "harder"] | None = None
    perceived_intensity: str | None = None
    perceived_exertion: Annotated[float, Field(strict=True, ge=1, le=10, allow_inf_nan=False)] | None = None
    feeling: Literal["strong", "neutral", "weak"] | None = None
    weak_reasons: tuple[str, ...] = ()
    strength_working_sets: Annotated[int, Field(strict=True, ge=0)] | None = None
    embedded_run_distance_km: FiniteNonNegative | None = None


class SessionExposure(AthleteStateContract):
    """One explicitly completed performance, deduplicated by its stored identity."""

    performance_id: NonEmptyText
    performed_on: date
    date_basis: Literal["user_reported", "legacy_scheduled_date", "direct_calendar_confirmation"]
    completion_kind: Literal["completed", "modified", "direct_confirmation"]
    performed_activity_type: str | None = None
    classification_basis: Literal[
        "completed_prescription",
        "direct_calendar_confirmation",
        "unknown_modified_activity",
    ]
    actual: ActualMetrics = Field(default_factory=ActualMetrics)
    prescribed_context: PrescribedContext | None = None
    missing_actual_fields: tuple[Literal[
        "distance_km", "duration_min", "pace_min_per_km", "perceived_intensity", "perceived_exertion",
        "strength_working_sets", "embedded_run_distance_km", "activity_type",
    ], ...] = ()
    source_refs: tuple[SourceReference, ...]
    lineage_session_ids: tuple[UUID, ...] = ()

    @field_validator("performed_on", mode="before")
    @classmethod
    def date_only(cls, value):
        return CalendarWorkoutRequest.require_calendar_date(value)


class RecoveryObservation(AthleteStateContract):
    checked_in_at: datetime
    feeling: str | None = None
    reasons: tuple[str, ...] = ()
    energy: int | None = None
    leg_freshness: int | None = None
    sleep_quality: int | None = None
    motivation: int | None = None
    pain_warning: str | None = None
    available_time_min: int | None = None
    notes: str | None = None
    source: SourceReference

    @field_validator("checked_in_at", mode="after")
    @classmethod
    def utc_timestamp(cls, value: datetime):
        # SQLite drops timezone metadata for DateTime(timezone=True). The storage
        # contract and query boundary are UTC, so restore that declared boundary.
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


class FutureCommitment(AthleteStateContract):
    """Known future work, explicitly separate from completed exposure."""

    commitment_id: NonEmptyText
    scheduled_date: date
    status: Literal["requested", "accepted", "recurring_template"]
    activity_type: str
    name: str | None = None
    is_fixed: bool
    prescribed: PrescribedContext
    source_refs: tuple[SourceReference, ...]
    lineage_session_ids: tuple[UUID, ...] = ()

    @field_validator("scheduled_date", mode="before")
    @classmethod
    def date_only(cls, value):
        return CalendarWorkoutRequest.require_calendar_date(value)


class CoverageStatement(AthleteStateContract):
    source: Literal["manual_application_records", "imported_activity_history", "recovery_checkins"]
    window: DateWindow
    status: Literal["partial", "unavailable", "records_present", "no_records"]
    detail: NonEmptyText


class AthleteStateSnapshot(AthleteStateContract):
    """Deterministic current-record projection bounded by a factual date cutoff."""

    schema_version: Literal[1] = 1
    derivation_version: Literal[DERIVATION_VERSION] = DERIVATION_VERSION
    projection_semantics: Literal[
        "current_records_with_dated_observations_through_cutoff"
    ] = "current_records_with_dated_observations_through_cutoff"
    cutoff_date: date
    history_window: DateWindow
    recovery_window: DateWindow
    commitment_window: DateWindow
    profile: ProfileState | None = None
    goals: tuple[Goal, ...] = ()
    goal_sources: tuple[SourceReference, ...] = ()
    declared_baseline: tuple[DeclaredObservation, ...] = ()
    capability_observations: tuple[CapabilityObservation, ...] = ()
    actual_exposures: tuple[SessionExposure, ...] = ()
    recovery_observations: tuple[RecoveryObservation, ...] = ()
    future_commitments: tuple[FutureCommitment, ...] = ()
    coverage: tuple[CoverageStatement, ...] = ()
    missing_data: tuple[MissingDataIndicator, ...] = ()
    conflicts: tuple[DataConflict, ...] = ()

    @field_validator("cutoff_date", mode="before")
    @classmethod
    def date_only(cls, value):
        return CalendarWorkoutRequest.require_calendar_date(value)

    @model_validator(mode="after")
    def windows_match_cutoff(self):
        if self.history_window.end_date != self.cutoff_date or self.recovery_window.end_date != self.cutoff_date:
            raise ValueError("History and recovery windows must end at the factual cutoff")
        return self


def _profile_source(saved: SavedTrainingProfile) -> SourceReference:
    return SourceReference(kind="training_profile", source_id="training_profile:1",
                           revision=saved.revision, record_semantics="current_revision")


def _source(kind: SourceKind, identity, *, semantics="immutable_record", revision=None):
    return SourceReference(kind=kind, source_id=f"{kind}:{identity}", revision=revision,
                           record_semantics=semantics)


def _lineage(session: Session, planned: PlannedSession) -> tuple[PlannedSession, ...]:
    items: list[PlannedSession] = []
    seen: set[UUID] = set()
    current = planned
    while current is not None:
        if current.id in seen:
            raise ValueError("Session lineage contains a cycle")
        seen.add(current.id)
        items.append(current)
        current = session.get(PlannedSession, current.supersedes_session_id) if current.supersedes_session_id else None
    return tuple(items)


def _planned_context(planned: PlannedSession) -> PrescribedContext:
    workout = planned.workout or {}
    return PrescribedContext(
        source_kind="accepted_session", activity_type=planned.session_type,
        subtype=workout.get("subtype"), intensity=planned.intensity,
        duration_min=planned.planned_duration_min, distance_km=workout.get("distance_km"),
    )


def _request_context(row: CalendarRequestRow) -> PrescribedContext:
    return PrescribedContext(
        source_kind="calendar_request", activity_type=row.activity_type,
        subtype=row.subtype, intensity=row.intensity,
        duration_min=row.duration_min, distance_km=row.distance_km,
    )


def _missing_actual_fields(actual: ActualMetrics, *, activity_known: bool) -> tuple[str, ...]:
    fields = [name for name in (
        "distance_km", "duration_min", "pace_min_per_km", "perceived_intensity", "perceived_exertion",
        "strength_working_sets", "embedded_run_distance_km",
    ) if getattr(actual, name) is None]
    if not activity_known:
        fields.append("activity_type")
    return tuple(fields)


def _outcome_exposures(session: Session, window: DateWindow):
    outcomes = session.scalars(
        select(SessionOutcome)
        .where(SessionOutcome.status.in_(("completed", "modified")))
        .options(joinedload(SessionOutcome.planned_session))
    ).all()
    exposures: list[SessionExposure] = []
    linked_request_ids: set[UUID] = set()
    performed_roots: set[UUID] = set()
    conflicts: list[DataConflict] = []
    chosen: dict[tuple[str, str], tuple[SessionOutcome, PlannedSession, tuple[PlannedSession, ...]]] = {}
    for outcome in sorted(outcomes, key=lambda item: (
            item.created_at.isoformat() if item.created_at else "", str(item.id))):
        planned = outcome.planned_session
        performed_on = outcome.actual_date or planned.scheduled_date
        if performed_on > window.end_date:
            continue
        lineage = _lineage(session, planned)
        performed_roots.add(lineage[-1].id)
        if planned.calendar_request_id:
            linked_request_ids.add(planned.calendar_request_id)
        if performed_on < window.start_date:
            continue
        key = (("request", str(planned.calendar_request_id)) if planned.calendar_request_id
               else ("lineage", str(lineage[-1].id)))
        previous = chosen.get(key)
        if previous is not None:
            conflicts.append(DataConflict(
                code="duplicate_performed_lineage",
                message="Multiple performed outcomes share one explicit request or session lineage; only the deepest/latest lineage record is projected.",
                source_refs=(
                    _source("session_outcome", previous[0].id,
                            semantics="current_record_with_dated_observation"),
                    _source("session_outcome", outcome.id,
                            semantics="current_record_with_dated_observation"),
                ),
            ))
        rank = (len(lineage), outcome.created_at.isoformat() if outcome.created_at else "", str(outcome.id))
        previous_rank = ((len(previous[2]), previous[0].created_at.isoformat()
                          if previous[0].created_at else "", str(previous[0].id))
                         if previous is not None else None)
        if previous_rank is None or rank > previous_rank:
            chosen[key] = (outcome, planned, lineage)

    for outcome, planned, lineage in chosen.values():
        performed_on = outcome.actual_date or planned.scheduled_date
        actual = ActualMetrics(
            duration_min=outcome.actual_duration_min,
            distance_km=outcome.actual_distance_km,
            pace_min_per_km=(outcome.actual_duration_min / outcome.actual_distance_km
                             if outcome.actual_duration_min is not None and outcome.actual_distance_km else None),
            interval_details=outcome.actual_interval_details,
            difficulty=outcome.difficulty,
            perceived_intensity=outcome.perceived_intensity,
            perceived_exertion=outcome.perceived_exertion,
            feeling=outcome.feeling,
            weak_reasons=tuple(outcome.weak_reasons or ()),
        )
        activity_known = outcome.status == "completed"
        source_refs = [
            _source("session_outcome", outcome.id,
                    semantics="current_record_with_dated_observation"),
            _source("planned_session", planned.id),
        ]
        if planned.calendar_request_id:
            source_refs.append(_source("calendar_request", planned.calendar_request_id,
                                       semantics="current_record_with_dated_observation"))
        exposures.append(SessionExposure(
            performance_id=f"session_outcome:{outcome.id}", performed_on=performed_on,
            date_basis="user_reported" if outcome.actual_date else "legacy_scheduled_date",
            completion_kind=outcome.status,
            performed_activity_type=planned.session_type if activity_known else None,
            classification_basis="completed_prescription" if activity_known else "unknown_modified_activity",
            actual=actual, prescribed_context=_planned_context(planned),
            missing_actual_fields=_missing_actual_fields(actual, activity_known=activity_known),
            source_refs=tuple(source_refs),
            lineage_session_ids=tuple(item.id for item in lineage),
        ))
    exposures.sort(key=lambda item: (item.performed_on, item.performance_id))
    return exposures, linked_request_ids, performed_roots, conflicts


def _direct_exposures(session: Session, window: DateWindow, linked_request_ids: set[UUID]):
    rows = session.scalars(select(CalendarRequestRow).where(
        CalendarRequestRow.completed_on.between(window.start_date, window.end_date)
    )).all()
    result = []
    for row in rows:
        if row.id in linked_request_ids:
            continue
        actual = ActualMetrics(
            duration_min=row.actual_duration_min,
            distance_km=row.actual_distance_km,
            pace_min_per_km=(row.actual_duration_min / row.actual_distance_km
                             if row.actual_duration_min is not None and row.actual_distance_km else None),
            interval_details=row.actual_interval_details,
            difficulty=row.actual_difficulty,
        )
        result.append(SessionExposure(
            performance_id=f"calendar_request:{row.id}", performed_on=row.completed_on,
            date_basis="direct_calendar_confirmation", completion_kind="direct_confirmation",
            performed_activity_type=row.activity_type,
            classification_basis="direct_calendar_confirmation", actual=actual,
            prescribed_context=_request_context(row),
            missing_actual_fields=_missing_actual_fields(actual, activity_known=True),
            source_refs=(_source("calendar_request", row.id,
                                semantics="current_record_with_dated_observation"),),
        ))
    return result


def _profile_projection(saved: SavedTrainingProfile | None, cutoff: date):
    if saved is None:
        return None, [], [], []
    profile = saved.profile
    source = _profile_source(saved)
    active_limitations = tuple(item for item in profile.limitations
                               if item.reported_on <= cutoff and not (item.cleared_on and item.cleared_on <= cutoff))
    state = ProfileState(
        source=source, gym_access=profile.gym_access,
        unavailable_equipment=profile.unavailable_equipment, familiarity=profile.familiarity,
        preferred_exercises=profile.preferred_exercises, avoided_exercises=profile.avoided_exercises,
        excluded_movements=profile.excluded_movements, dance_styles=profile.dance_styles,
        dance_demands=profile.dance_demands, available_weekdays=profile.available_weekdays,
        preferred_session_minutes=profile.preferred_session_minutes,
        additional_preferences=profile.additional_preferences, active_limitations=active_limitations,
    )
    declared: list[DeclaredObservation] = []
    capabilities: list[CapabilityObservation] = []
    missing: list[MissingDataIndicator] = []
    if profile.mileage and profile.mileage.period_end <= cutoff:
        declared.append(DeclaredObservation(
            metric="average_run_distance_per_week", value=profile.mileage.average_km_per_week,
            unit="km_per_week", period=DateWindow(start_date=profile.mileage.period_start,
                                                   end_date=profile.mileage.period_end,
                                                   boundary="local_calendar_date"), source=source,
        ))
        if profile.mileage.period_end < cutoff - timedelta(days=21):
            missing.append(MissingDataIndicator(
                code="running_mileage_stale", scope="profile", status="stale",
                message="Self-reported running distance is more than four weeks old.",
            ))
    else:
        missing.append(MissingDataIndicator(code="running_mileage_unknown", scope="profile", status="missing",
                                            message="Self-reported recent running distance is unknown at the cutoff."))
    if profile.recent_run_frequency and profile.recent_run_frequency.period_end <= cutoff:
        declared.append(DeclaredObservation(
            metric="recent_runs_per_week", value=profile.recent_run_frequency.runs_per_week,
            unit="sessions_per_week", observed_on=profile.recent_run_frequency.period_end,
            period_start_known=False, source=source,
        ))
        missing.append(MissingDataIndicator(
            code="run_frequency_period_start_unknown", scope="profile", status="partial",
            message="The self-reported recent run frequency has a period end but no stored period start.",
        ))
    if profile.longest_run and profile.longest_run.performed_on <= cutoff:
        declared.append(DeclaredObservation(
            metric="longest_recent_run", value=profile.longest_run.distance_km, unit="km",
            observed_on=profile.longest_run.performed_on, source=source,
        ))
    if profile.running_benchmark and profile.running_benchmark.as_of <= cutoff:
        benchmark = profile.running_benchmark
        capabilities.append(CapabilityObservation(
            kind="actual_benchmark" if benchmark.kind == "actual" else "estimated_benchmark",
            distance=benchmark.distance, elapsed_seconds=benchmark.elapsed_seconds,
            observed_on=benchmark.as_of, source=source,
        ))
    elif profile.running_benchmark is None:
        missing.append(MissingDataIndicator(
            code="running_benchmark_unknown", scope="capability", status="missing",
            message="No current running performance benchmark is saved.",
        ))
    profile_dates = [
        *([profile.mileage.period_end] if profile.mileage else []),
        *([profile.recent_run_frequency.period_end] if profile.recent_run_frequency else []),
        *([profile.longest_run.performed_on] if profile.longest_run else []),
        *([profile.running_benchmark.as_of] if profile.running_benchmark else []),
    ]
    if any(item > cutoff for item in profile_dates):
        missing.append(MissingDataIndicator(
            code="profile_observation_after_cutoff", scope="profile", status="partial",
            message="One or more current profile observations fall after the cutoff and were excluded.",
        ))
    return state, declared, capabilities, missing


def _recovery_projection(session: Session, cutoff: date):
    rows = get_recent_checkins(session, days=RECOVERY_DAYS, as_of=cutoff)
    return [RecoveryObservation(
        checked_in_at=row.checked_in_at, feeling=row.feeling, reasons=tuple(row.reasons or ()),
        energy=row.energy, leg_freshness=row.leg_freshness, sleep_quality=row.sleep_quality,
        motivation=row.motivation, pain_warning=row.pain_warning,
        available_time_min=row.available_time_min, notes=row.notes,
        source=_source("recovery_checkin", row.id,
                       semantics="current_record_with_dated_observation"),
    ) for row in sorted(rows, key=lambda item: (item.checked_in_at, str(item.id)))]


def _accepted_commitments(session: Session, window: DateWindow, cutoff: date,
                          performed_roots: set[UUID]):
    rows = session.scalars(
        select(PlannedSession).join(PlanVersion).where(
            PlanVersion.status == "accepted",
            PlannedSession.scheduled_date.between(max(window.start_date, cutoff),
                                                   window.end_date),
        ).options(joinedload(PlannedSession.plan_version))
    ).all()
    chosen: dict[tuple[str, str], tuple[int, PlannedSession, tuple[PlannedSession, ...]]] = {}
    for planned in rows:
        lineage = _lineage(session, planned)
        root = lineage[-1].id
        if root in performed_roots:
            continue
        key = ("request", str(planned.calendar_request_id)) if planned.calendar_request_id else ("lineage", str(root))
        candidate = (len(lineage), planned, lineage)
        previous = chosen.get(key)
        if previous is None or (candidate[0], str(planned.id)) > (previous[0], str(previous[1].id)):
            chosen[key] = candidate
    return [item for _, item in sorted(chosen.items(), key=lambda pair: (
        pair[1][1].scheduled_date, pair[0]))]


def _future_commitments(session: Session, saved: SavedTrainingProfile | None, window: DateWindow,
                        cutoff: date, linked_request_ids: set[UUID], performed_roots: set[UUID]):
    request_rows = session.scalars(select(CalendarRequestRow).where(
        CalendarRequestRow.request_date.between(max(window.start_date, cutoff),
                                                window.end_date)
    )).all()
    requests = {row.id: row for row in request_rows if row.completed_on is None and row.id not in linked_request_ids}
    commitments: dict[str, FutureCommitment] = {}
    represented_requests: set[UUID] = set()
    for _, planned, lineage in _accepted_commitments(session, window, cutoff, performed_roots):
        refs = [_source("planned_session", planned.id)]
        if planned.calendar_request_id:
            represented_requests.add(planned.calendar_request_id)
            refs.append(_source("calendar_request", planned.calendar_request_id,
                                semantics="current_record_with_dated_observation"))
        identity = (f"calendar_request:{planned.calendar_request_id}" if planned.calendar_request_id
                    else f"planned_session:{lineage[-1].id}")
        commitments[identity] = FutureCommitment(
            commitment_id=identity, scheduled_date=planned.scheduled_date, status="accepted",
            activity_type=planned.session_type, name=planned.name, is_fixed=planned.is_fixed,
            prescribed=_planned_context(planned), source_refs=tuple(refs),
            lineage_session_ids=tuple(item.id for item in lineage),
        )
    for request_id, row in requests.items():
        if request_id in represented_requests:
            continue
        identity = f"calendar_request:{row.id}"
        commitments[identity] = FutureCommitment(
            commitment_id=identity, scheduled_date=row.request_date, status="requested",
            activity_type=row.activity_type, is_fixed=True, prescribed=_request_context(row),
            source_refs=(_source("calendar_request", row.id,
                                 semantics="current_record_with_dated_observation"),),
        )

    if saved is not None:
        occurrence_rows = session.scalars(select(RecurringCalendarOccurrence).where(
            RecurringCalendarOccurrence.week_start.between(
                window.start_date - timedelta(days=window.start_date.weekday()), window.end_date)
        )).all()
        occurrence_by_key = {(row.template_id, row.week_start): row for row in occurrence_rows}
        profile_source = _profile_source(saved)
        for template in saved.profile.commitments:
            day = max(window.start_date, cutoff, template.starts_on)
            while day <= window.end_date:
                if day.weekday() != template.weekday:
                    day += timedelta(days=1)
                    continue
                if template.ends_on is not None and day > template.ends_on:
                    break
                week_start = day - timedelta(days=day.weekday())
                occurrence = occurrence_by_key.get((template.id, week_start))
                template_ref = _source("recurring_template", template.id,
                                       semantics="current_revision", revision=saved.revision)
                if occurrence is None:
                    identity = f"recurring_template:{template.id}:{day.isoformat()}"
                    workout = template.workout
                    commitments[identity] = FutureCommitment(
                        commitment_id=identity, scheduled_date=day, status="recurring_template",
                        activity_type=workout.activity_type, name=template.name, is_fixed=True,
                        prescribed=PrescribedContext(
                            source_kind="recurring_template", activity_type=workout.activity_type,
                            subtype=getattr(workout, "subtype", None), intensity=getattr(workout, "intensity", None),
                            duration_min=getattr(workout, "duration_min", None),
                            distance_km=getattr(workout, "distance_km", None),
                        ), source_refs=(profile_source, template_ref),
                    )
                elif occurrence.request_id is not None:
                    identity = f"calendar_request:{occurrence.request_id}"
                    existing = commitments.get(identity)
                    if existing is not None and template_ref not in existing.source_refs:
                        commitments[identity] = existing.model_copy(
                            update={"source_refs": (*existing.source_refs, profile_source, template_ref)})
                day += timedelta(days=7)
    return tuple(sorted(commitments.values(), key=lambda item: (item.scheduled_date, item.commitment_id)))


def build_athlete_state_snapshot(
    session: Session,
    *,
    cutoff: date,
    commitment_start: date,
    commitment_end: date,
) -> AthleteStateSnapshot:
    """Project current saved facts without writes, imports, model calls, or inference."""

    cutoff = CalendarWorkoutRequest.require_calendar_date(cutoff)
    commitment_window = DateWindow(start_date=commitment_start, end_date=commitment_end,
                                   boundary="local_calendar_date")
    history_window = DateWindow(start_date=cutoff - timedelta(days=HISTORY_DAYS - 1), end_date=cutoff,
                                boundary="local_calendar_date")
    recovery_window = DateWindow(start_date=cutoff - timedelta(days=RECOVERY_DAYS - 1), end_date=cutoff,
                                 boundary="utc_calendar_day")
    with session.no_autoflush:
        saved = get_training_profile(session)
        goals = list_goals(session, include_archived=False)
        profile, declared, capabilities, missing = _profile_projection(saved, cutoff)
        outcome_exposures, linked_request_ids, performed_roots, conflicts = _outcome_exposures(
            session, history_window)
        direct_exposures = _direct_exposures(session, history_window, linked_request_ids)
        exposures = tuple(sorted((*outcome_exposures, *direct_exposures),
                                 key=lambda item: (item.performed_on, item.performance_id)))
        recovery = tuple(_recovery_projection(session, cutoff))
        commitments = _future_commitments(session, saved, commitment_window, cutoff,
                                          linked_request_ids, performed_roots)

    active_goals = tuple(goal for goal in goals if goal.status == "active")
    if saved is None:
        missing.append(MissingDataIndicator(code="profile_not_saved", scope="profile", status="missing",
                                            message="Training profile has not been saved."))
        missing.append(MissingDataIndicator(code="running_mileage_unknown", scope="profile", status="missing",
                                            message="Self-reported recent running distance is unknown at the cutoff."))
    elif saved.profile.gym_access is None:
        missing.append(MissingDataIndicator(code="equipment_access_unknown", scope="profile", status="missing",
                                            message="Equipment access is unknown."))
    if not active_goals:
        missing.append(MissingDataIndicator(code="active_goals_missing", scope="goals", status="missing",
                                            message="No active goals are configured."))
    missing.append(MissingDataIndicator(
        code="imported_activity_history_unavailable", scope="history", status="unavailable",
        message="Imported activity history is not connected; manual records do not establish complete coverage.",
    ))
    if not exposures:
        missing.append(MissingDataIndicator(
            code="manual_history_no_records", scope="history", status="partial",
            message="No completed manual records occur in the observation window; this does not prove zero training.",
        ))
    if not recovery:
        missing.append(MissingDataIndicator(
            code="recovery_no_records", scope="recovery", status="missing",
            message="No recovery check-ins occur in the recovery window.",
        ))

    goal_sources = tuple(_source("training_goal", goal.id, semantics="current_revision", revision=goal.revision)
                         for goal in goals)
    coverage = (
        CoverageStatement(
            source="manual_application_records", window=history_window,
            status="partial" if exposures else "no_records",
            detail="Stored completion records are included, but their absence does not prove no training.",
        ),
        CoverageStatement(
            source="imported_activity_history", window=history_window, status="unavailable",
            detail="No Garmin or other imported activity adapter is connected to this projection.",
        ),
        CoverageStatement(
            source="recovery_checkins", window=recovery_window,
            status="records_present" if recovery else "no_records",
            detail="Check-ins use inclusive UTC calendar-day boundaries.",
        ),
    )
    return AthleteStateSnapshot(
        cutoff_date=cutoff, history_window=history_window, recovery_window=recovery_window,
        commitment_window=commitment_window, profile=profile, goals=goals,
        goal_sources=goal_sources, declared_baseline=tuple(declared),
        capability_observations=tuple(capabilities), actual_exposures=exposures,
        recovery_observations=recovery, future_commitments=commitments,
        coverage=coverage, missing_data=tuple(missing), conflicts=tuple(conflicts),
    )


__all__ = [
    "ActualMetrics", "AthleteStateSnapshot", "CapabilityObservation", "CoverageStatement",
    "DERIVATION_VERSION", "DateWindow", "DeclaredObservation", "FutureCommitment",
    "MissingDataIndicator", "PrescribedContext", "ProfileState", "RecoveryObservation",
    "SessionExposure", "SourceReference", "build_athlete_state_snapshot",
]
