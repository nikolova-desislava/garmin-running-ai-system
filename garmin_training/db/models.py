from __future__ import annotations

from datetime import date, datetime, time
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Time,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from garmin_training.db.base import Base


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class ActivityImport(TimestampMixin, Base):
    __tablename__ = "activity_imports"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    result: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)


class ImportedActivity(TimestampMixin, Base):
    """Recorded activity summaries, independent of planned workouts."""

    __tablename__ = "imported_activities"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    identity: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    import_id: Mapped[UUID] = mapped_column(ForeignKey("activity_imports.id"), nullable=False)
    activity_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    sport: Mapped[str] = mapped_column(String(100), nullable=False)
    content: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)


class RunDetail(Base):
    __tablename__ = "run_details"

    activity_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("imported_activities.id"), primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    content: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class WeeklyTrainingTargets(TimestampMixin, Base):
    __tablename__ = "weekly_training_targets"
    __table_args__ = (
        CheckConstraint("run_days IS NULL OR run_days BETWEEN 0 AND 7", name="ck_weekly_target_runs"),
        CheckConstraint("strength_days IS NULL OR strength_days BETWEEN 0 AND 7", name="ck_weekly_target_strength"),
        CheckConstraint("dance_days IS NULL OR dance_days BETWEEN 0 AND 7", name="ck_weekly_target_dance"),
        CheckConstraint("recovery_days IS NULL OR recovery_days BETWEEN 0 AND 7", name="ck_weekly_target_recovery"),
        CheckConstraint("run_days + recovery_days <= 7", name="ck_weekly_runs_recovery"),
        CheckConstraint("strength_days + recovery_days <= 7", name="ck_weekly_strength_recovery"),
        CheckConstraint("dance_days + recovery_days <= 7", name="ck_weekly_dance_recovery"),
    )

    week_start: Mapped[date] = mapped_column(Date, primary_key=True)
    run_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    strength_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    dance_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    recovery_days: Mapped[int | None] = mapped_column(Integer, nullable=True)


GOAL_TARGET_TYPE = JSON().with_variant(JSONB(), "postgresql")


class TrainingProfile(TimestampMixin, Base):
    """Single-user profile; JSON validated by training_profile, writes revision-checked."""

    __tablename__ = "training_profile"
    __table_args__ = (
        CheckConstraint("id = 1", name="ck_training_profile_singleton"),
        CheckConstraint("revision > 0", name="ck_training_profile_revision"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[dict[str, Any]] = mapped_column(GOAL_TARGET_TYPE, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class TrainingGoal(TimestampMixin, Base):
    """Single-user structured planning goal.

    Goal priorities are meaningful only for active goals.  The service keeps
    them normalized to 1..N; the partial unique index protects the same rule
    at the database boundary.
    """

    __tablename__ = "training_goals"
    __table_args__ = (
        CheckConstraint("intent IN ('improve', 'maintain', 'prepare')", name="ck_training_goal_intent"),
        CheckConstraint("status IN ('active', 'paused', 'archived')", name="ck_training_goal_status"),
        CheckConstraint("priority > 0", name="ck_training_goal_priority"),
        CheckConstraint("revision > 0", name="ck_training_goal_revision"),
        Index(
            "uq_training_goal_active_priority",
            "priority",
            unique=True,
            postgresql_where=text("status = 'active'"),
            sqlite_where=text("status = 'active'"),
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    focus_key: Mapped[str] = mapped_column(String(120), nullable=False)
    intent: Mapped[str] = mapped_column(String(20), nullable=False)
    priority: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    target: Mapped[dict[str, Any] | None] = mapped_column(GOAL_TARGET_TYPE, nullable=True)
    deadline: Mapped[date | None] = mapped_column(Date, nullable=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class CalendarWorkoutRequest(Base):
    """User calendar inputs, independent of plans and weekly target records.

    Non-null workout details are supplied inputs; null means unresolved.
    The input contract lives in garmin_training.calendar_requests. CRUD and
    contract-to-row conversion will be added separately.
    """

    __tablename__ = "calendar_workout_requests"
    __table_args__ = (
        Index("ix_calendar_requests_week_date", "week_start", "request_date"),
        CheckConstraint(
            "activity_type IN ('run', 'strength', 'dance', 'other', 'recovery')",
            name="ck_calendar_request_activity",
        ),
        CheckConstraint(
            "subtype IS NULL OR "
            "(activity_type = 'run' AND subtype IN ('easy', 'long', 'intervals', 'tempo')) OR "
            "(activity_type = 'strength' AND subtype IN ('upper_body', 'lower_body', 'hyrox', 'full_body'))",
            name="ck_calendar_request_subtype",
        ),
        CheckConstraint(
            "intensity IS NULL OR intensity IN ('very_easy', 'easy', 'moderate', 'hard', 'variable')",
            name="ck_calendar_request_intensity",
        ),
        CheckConstraint("activity_type <> 'recovery' OR intensity IS NULL",
                        name="ck_calendar_request_recovery"),
        CheckConstraint("actual_distance_km IS NULL OR actual_distance_km > 0",
                        name="ck_calendar_request_actual_distance"),
        CheckConstraint("actual_duration_min IS NULL OR actual_duration_min >= 0",
                        name="ck_calendar_request_actual_duration"),
        CheckConstraint(
            "actual_difficulty IS NULL OR actual_difficulty IN ('easier', 'as_expected', 'harder')",
            name="ck_calendar_request_actual_difficulty",
        ),
        CheckConstraint(
            "distance_km IS NULL OR "
            "(activity_type = 'run' AND distance_km > 0 AND distance_km <= 1.7976931348623157e308)",
            name="ck_calendar_request_distance",
        ),
        CheckConstraint(
            "duration_min IS NULL OR "
            "(activity_type IN ('strength', 'dance', 'other') "
            "AND duration_min > 0 AND duration_min <= 1.7976931348623157e308)",
            name="ck_calendar_request_duration",
        ),
        CheckConstraint(
            "(activity_type = 'other' AND description IS NOT NULL "
            "AND length(trim(description)) BETWEEN 1 AND 200) OR "
            "(activity_type <> 'other' AND description IS NULL)",
            name="ck_calendar_request_description",
        ),
        # Date arithmetic differs across the production and test databases.
        CheckConstraint("EXTRACT(ISODOW FROM week_start) = 1", name="ck_calendar_request_monday").ddl_if(dialect="postgresql"),
        CheckConstraint("request_date BETWEEN week_start AND week_start + 6", name="ck_calendar_request_week").ddl_if(dialect="postgresql"),
        CheckConstraint("strftime('%w', week_start) = '1'", name="ck_calendar_request_monday").ddl_if(dialect="sqlite"),
        CheckConstraint("request_date BETWEEN week_start AND date(week_start, '+6 days')", name="ck_calendar_request_week").ddl_if(dialect="sqlite"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    week_start: Mapped[date] = mapped_column(Date, nullable=False)
    request_date: Mapped[date] = mapped_column(Date, nullable=False)
    activity_type: Mapped[str] = mapped_column(String(20), nullable=False)
    subtype: Mapped[str | None] = mapped_column(String(30), nullable=True)
    # Explicit user confirmation; optional requested amounts are not actual metrics.
    completed_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    distance_km: Mapped[float | None] = mapped_column(Float, nullable=True)
    duration_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    intensity: Mapped[str | None] = mapped_column(String(20), nullable=True)
    description: Mapped[str | None] = mapped_column(String(200), nullable=True)
    actual_distance_km: Mapped[float | None] = mapped_column(Float, nullable=True)
    actual_duration_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    actual_difficulty: Mapped[str | None] = mapped_column(String(20), nullable=True)
    actual_interval_details: Mapped[str | None] = mapped_column(Text, nullable=True)


class RecurringCalendarOccurrence(Base):
    """One template occurrence per week, retained after deletion to prevent recreation."""

    __tablename__ = "recurring_calendar_occurrences"
    template_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    week_start: Mapped[date] = mapped_column(Date, primary_key=True)
    request_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("calendar_workout_requests.id", ondelete="SET NULL"), unique=True)
    template: Mapped[dict[str, Any]] = mapped_column(JSON().with_variant(JSONB(), "postgresql"), nullable=False)
    overridden: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))


class TrainingPlan(TimestampMixin, Base):
    __tablename__ = "training_plans"
    __table_args__ = (
        CheckConstraint("start_date <= end_date", name="ck_training_plan_date_order"),
        CheckConstraint(
            "status IN ('draft', 'active', 'completed', 'superseded')",
            name="ck_training_plan_status",
        ),
        UniqueConstraint("start_date", "end_date", name="uq_training_plan_window"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="draft", nullable=False)

    versions: Mapped[list[PlanVersion]] = relationship(
        back_populates="training_plan", cascade="all, delete-orphan", order_by="PlanVersion.version_number"
    )
    revision_requests: Mapped[list[RevisionRequest]] = relationship(
        back_populates="training_plan",
        cascade="all, delete-orphan",
        foreign_keys="RevisionRequest.training_plan_id",
    )


class TrainingOutlookRevisionRecord(TimestampMixin, Base):
    """Immutable persisted four-week outlook; content is validated by domain contracts."""

    __tablename__ = "training_outlook_revisions"
    __table_args__ = (
        CheckConstraint("revision_number > 0", name="ck_training_outlook_revision_positive"),
        CheckConstraint("start_date <= end_date", name="ck_training_outlook_date_order"),
        CheckConstraint(
            "status IN ('current', 'superseded')",
            name="ck_training_outlook_status",
        ),
        UniqueConstraint("outlook_id", "revision_number", name="uq_training_outlook_revision"),
        Index(
            "uq_training_outlook_one_current",
            "status",
            unique=True,
            postgresql_where=text("status = 'current'"),
            sqlite_where=text("status = 'current'"),
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    outlook_id: Mapped[UUID] = mapped_column(Uuid, nullable=False, index=True)
    revision_number: Mapped[int] = mapped_column(Integer, nullable=False)
    parent_revision_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("training_outlook_revisions.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="current")
    start_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    factual_cutoff: Mapped[date] = mapped_column(Date, nullable=False)
    input_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    content: Mapped[dict[str, Any]] = mapped_column(GOAL_TARGET_TYPE, nullable=False)


class PlanVersion(TimestampMixin, Base):
    __tablename__ = "plan_versions"
    __table_args__ = (
        CheckConstraint("version_number > 0", name="ck_plan_version_positive"),
        CheckConstraint(
            "status IN ('draft', 'accepted', 'superseded')",
            name="ck_plan_version_status",
        ),
        UniqueConstraint("training_plan_id", "version_number", name="uq_plan_version_number"),
        Index(
            "uq_plan_version_one_accepted",
            "training_plan_id",
            unique=True,
            postgresql_where=text("status = 'accepted'"),
            sqlite_where=text("status = 'accepted'"),
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    training_plan_id: Mapped[UUID] = mapped_column(
        ForeignKey("training_plans.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="draft", nullable=False)
    focus: Mapped[str] = mapped_column(Text, nullable=False)
    main_risk: Mapped[str] = mapped_column(Text, nullable=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    load_check: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    risk_flags: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    adjustments: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    rendered_markdown: Mapped[str] = mapped_column(Text, nullable=False)
    planner_metadata: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    training_plan: Mapped[TrainingPlan] = relationship(back_populates="versions")
    sessions: Mapped[list[PlannedSession]] = relationship(
        back_populates="plan_version", cascade="all, delete-orphan"
    )


class PlannedSession(TimestampMixin, Base):
    __tablename__ = "planned_sessions"
    __table_args__ = (
        CheckConstraint(
            "session_type IN ('run', 'strength', 'hyrox', 'dance', 'recovery', 'rest', 'prehab', 'mixed')",
            name="ck_planned_session_type",
        ),
        CheckConstraint(
            "intensity IN ('very_easy', 'easy', 'moderate', 'hard', 'variable', 'not_reported')",
            name="ck_planned_session_intensity",
        ),
        CheckConstraint(
            "lower_body_load IN ('none', 'low', 'low_to_medium', 'medium', 'medium_to_high', 'high', 'not_reported')",
            name="ck_planned_session_lower_body_load",
        ),
        CheckConstraint("planned_duration_min IS NULL OR planned_duration_min >= 0", name="ck_planned_duration"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    plan_version_id: Mapped[UUID] = mapped_column(
        ForeignKey("plan_versions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    supersedes_session_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("planned_sessions.id", ondelete="SET NULL"), nullable=True
    )
    scheduled_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    scheduled_time: Mapped[time | None] = mapped_column(Time, nullable=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    template_id: Mapped[str] = mapped_column(String(100), nullable=False)
    session_type: Mapped[str] = mapped_column(String(30), nullable=False)
    intensity: Mapped[str] = mapped_column(String(30), nullable=False)
    planned_duration_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    # Snapshot values, deliberately not a foreign key to mutable calendar inputs.
    calendar_request_id: Mapped[UUID | None] = mapped_column(Uuid, nullable=True)
    workout: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    lower_body_load: Mapped[str] = mapped_column(String(30), nullable=False)
    exercises: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    run_format: Mapped[str | None] = mapped_column(Text, nullable=True)
    purpose: Mapped[str] = mapped_column(Text, nullable=False)
    fallback: Mapped[str] = mapped_column(Text, nullable=False)
    is_fixed: Mapped[bool] = mapped_column(default=False, nullable=False)

    plan_version: Mapped[PlanVersion] = relationship(back_populates="sessions")
    supersedes: Mapped[PlannedSession | None] = relationship(remote_side="PlannedSession.id")
    outcome: Mapped[SessionOutcome | None] = relationship(
        back_populates="planned_session", cascade="all, delete-orphan", uselist=False
    )


class RecoveryCheckIn(TimestampMixin, Base):
    __tablename__ = "recovery_checkins"
    __table_args__ = (
        CheckConstraint("energy IS NULL OR energy BETWEEN 1 AND 5", name="ck_checkin_energy"),
        CheckConstraint("leg_freshness IS NULL OR leg_freshness BETWEEN 1 AND 5", name="ck_checkin_legs"),
        CheckConstraint("sleep_quality IS NULL OR sleep_quality BETWEEN 1 AND 5", name="ck_checkin_sleep"),
        CheckConstraint("motivation IS NULL OR motivation BETWEEN 1 AND 5", name="ck_checkin_motivation"),
        CheckConstraint("available_time_min IS NULL OR available_time_min >= 0", name="ck_checkin_time"),
        CheckConstraint("feeling IS NULL OR feeling IN ('great', 'neutral', 'low')", name="ck_checkin_feeling"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    checked_in_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    energy: Mapped[int | None] = mapped_column(Integer, nullable=True)
    leg_freshness: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sleep_quality: Mapped[int | None] = mapped_column(Integer, nullable=True)
    motivation: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pain_warning: Mapped[str | None] = mapped_column(Text, nullable=True)
    available_time_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    feeling: Mapped[str | None] = mapped_column(String(10), nullable=True)
    reasons: Mapped[list[str] | None] = mapped_column(JSON(none_as_null=True), nullable=True)


class SessionOutcome(TimestampMixin, Base):
    __tablename__ = "session_outcomes"
    __table_args__ = (
        CheckConstraint(
            "status IN ('completed', 'modified', 'skipped', 'moved')",
            name="ck_session_outcome_status",
        ),
        CheckConstraint("actual_duration_min IS NULL OR actual_duration_min >= 0", name="ck_actual_duration"),
        CheckConstraint("perceived_exertion IS NULL OR perceived_exertion BETWEEN 1 AND 10", name="ck_outcome_rpe"),
        CheckConstraint("feeling IS NULL OR feeling IN ('strong', 'neutral', 'weak')", name="ck_outcome_feeling"),
        CheckConstraint(
            "difficulty IS NULL OR difficulty IN ('easier', 'as_expected', 'harder')",
            name="ck_outcome_difficulty",
        ),
        CheckConstraint("actual_distance_km IS NULL OR actual_distance_km > 0", name="ck_outcome_actual_distance"),
        UniqueConstraint("planned_session_id", name="uq_outcome_planned_session"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    planned_session_id: Mapped[UUID] = mapped_column(
        ForeignKey("planned_sessions.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    actual_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    actual_duration_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    actual_distance_km: Mapped[float | None] = mapped_column(Float, nullable=True)
    actual_interval_details: Mapped[str | None] = mapped_column(Text, nullable=True)
    difficulty: Mapped[str | None] = mapped_column(String(20), nullable=True)
    perceived_intensity: Mapped[str | None] = mapped_column(String(30), nullable=True)
    perceived_exertion: Mapped[float | None] = mapped_column(Float, nullable=True)
    feeling: Mapped[str | None] = mapped_column(String(10), nullable=True)
    weak_reasons: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    change_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    replacement_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    planned_session: Mapped[PlannedSession] = relationship(back_populates="outcome")


class AssistantThread(TimestampMixin, Base):
    """Durable conversation cursor; domain records remain the training authority."""

    __tablename__ = "assistant_threads"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'closed')", name="ck_assistant_thread_status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    selected_week: Mapped[date] = mapped_column(Date, nullable=False)
    selected_session_id: Mapped[UUID | None] = mapped_column(Uuid, nullable=True)
    messages: Mapped[list[dict[str, Any]]] = mapped_column(GOAL_TARGET_TYPE, nullable=False, default=list)


class AssistantRun(TimestampMixin, Base):
    """One inspectable model/tool execution, including failures and measured usage."""

    __tablename__ = "assistant_runs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('running', 'completed', 'failed', 'cancelled', 'awaiting_approval')",
            name="ck_assistant_run_status",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    thread_id: Mapped[UUID] = mapped_column(
        ForeignKey("assistant_threads.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="running")
    request: Mapped[str] = mapped_column(Text, nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(80), nullable=False)
    model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    state: Mapped[dict[str, Any]] = mapped_column(GOAL_TARGET_TYPE, nullable=False, default=dict)
    trace: Mapped[list[dict[str, Any]]] = mapped_column(GOAL_TARGET_TYPE, nullable=False, default=list)
    usage: Mapped[dict[str, Any]] = mapped_column(GOAL_TARGET_TYPE, nullable=False, default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class AssistantProposal(TimestampMixin, Base):
    """Pending assistant suggestion. Only explicit acceptance may change a plan."""

    __tablename__ = "assistant_proposals"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('exercise_substitution', 'session_adjustment', 'week_schedule')",
            name="ck_assistant_proposal_kind",
        ),
        CheckConstraint(
            "status IN ('pending', 'accepted', 'rejected', 'expired')",
            name="ck_assistant_proposal_status",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    thread_id: Mapped[UUID] = mapped_column(
        ForeignKey("assistant_threads.id", ondelete="CASCADE"), nullable=False, index=True
    )
    run_id: Mapped[UUID] = mapped_column(
        ForeignKey("assistant_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    source_version_id: Mapped[UUID] = mapped_column(
        ForeignKey("plan_versions.id", ondelete="CASCADE"), nullable=False
    )
    source_session_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("planned_sessions.id", ondelete="CASCADE"), nullable=True
    )
    source_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    candidate_id: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(GOAL_TARGET_TYPE, nullable=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_refs: Mapped[list[str]] = mapped_column(GOAL_TARGET_TYPE, nullable=False, default=list)
    accepted_version_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("plan_versions.id", ondelete="SET NULL"), nullable=True
    )


class RevisionRequest(TimestampMixin, Base):
    __tablename__ = "revision_requests"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'completed', 'failed', 'cancelled')",
            name="ck_revision_request_status",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    training_plan_id: Mapped[UUID] = mapped_column(
        ForeignKey("training_plans.id", ondelete="CASCADE"), nullable=False, index=True
    )
    from_version_id: Mapped[UUID] = mapped_column(ForeignKey("plan_versions.id"), nullable=False)
    to_version_id: Mapped[UUID | None] = mapped_column(ForeignKey("plan_versions.id"), nullable=True)
    recovery_checkin_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("recovery_checkins.id", ondelete="SET NULL"), nullable=True
    )
    feedback: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)
    failure_details: Mapped[str | None] = mapped_column(Text, nullable=True)

    training_plan: Mapped[TrainingPlan] = relationship(
        back_populates="revision_requests", foreign_keys=[training_plan_id]
    )
    from_version: Mapped[PlanVersion] = relationship(foreign_keys=[from_version_id])
    to_version: Mapped[PlanVersion | None] = relationship(foreign_keys=[to_version_id])
    recovery_checkin: Mapped[RecoveryCheckIn | None] = relationship()
