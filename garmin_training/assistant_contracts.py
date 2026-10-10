"""Strict contracts shared by the planning assistant, UI, and evaluations."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


Text = Annotated[str, Field(strict=True, min_length=1)]
AssistantAction = Literal[
    "explain_workout", "answer_evidence", "inspect_week", "propose_substitution",
    "propose_session_adjustment", "propose_week_schedule", "clarify",
]


class AssistantContract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)


class ExerciseView(AssistantContract):
    name: Text
    exercise_key: str | None = None
    sets: float | int | str | None = None
    reps: float | int | str | None = None
    duration: str | None = None
    distance: str | None = None
    rest: str | None = None
    notes: str | None = None
    movement_patterns: tuple[str, ...] = ()
    roles: tuple[str, ...] = ()
    muscle_tags: tuple[str, ...] = ()
    goal_tags: tuple[str, ...] = ()
    combine_with: tuple[str, ...] = ()
    demand: dict = Field(default_factory=dict)
    catalogue_source: str | None = None


class WorkoutRationale(AssistantContract):
    status: Literal["recorded", "changed", "unavailable"] = "unavailable"
    intention_id: str | None = None
    intent: dict = Field(default_factory=dict)
    reasons: tuple[str, ...] = ()
    decisions: tuple[dict, ...] = ()
    composition: dict = Field(default_factory=dict)
    dose: dict = Field(default_factory=dict)
    original_prescription: dict = Field(default_factory=dict)
    limitations: tuple[str, ...] = ()


class WorkoutView(AssistantContract):
    session_id: UUID
    version_id: UUID
    date: date
    name: Text
    session_type: str
    intensity: str
    lower_body_load: str
    duration_min: float | None = None
    distance_km: float | None = None
    purpose: str
    fallback: str
    run_format: str | None = None
    exercises: tuple[ExerciseView, ...] = ()
    fixed: bool = False
    completed: bool = False
    outcome: dict | None = None
    source_refs: tuple[str, ...]
    rationale: WorkoutRationale = WorkoutRationale()


class WeekView(AssistantContract):
    week_start: date
    week_end: date
    plan_version_id: UUID | None = None
    plan_focus: str | None = None
    workouts: tuple[WorkoutView, ...] = ()
    goals: tuple[dict, ...] = ()
    recovery: tuple[dict, ...] = ()
    missing_data: tuple[str, ...] = ()
    source_fingerprint: str
    context_kind: Literal["accepted", "preview"] = "accepted"
    context_id: str | None = None
    outlook: dict = Field(default_factory=dict)
    athlete_baseline: tuple[dict, ...] = ()
    actual_history: tuple[dict, ...] = ()
    profile_context: dict = Field(default_factory=dict)
    audit_findings: tuple[str, ...] = ()


class AssistantDecision(AssistantContract):
    action: AssistantAction
    evidence_query: str | None = None
    target_exercise: str | None = None
    requested_equipment: tuple[str, ...] = ()
    adjustment_reason: Literal["equipment", "preference", "limited_time", "ordinary_fatigue"] | None = None
    clarification: str | None = None

    @model_validator(mode="after")
    def validate_decision(self):
        if self.action == "clarify" and not self.clarification:
            raise ValueError("A clarification action requires a question")
        if self.action == "propose_substitution" and not self.target_exercise:
            raise ValueError("Exercise substitution requires a target exercise")
        if self.action == "propose_session_adjustment" and not self.adjustment_reason:
            raise ValueError("Session adjustment requires a supported reason")
        return self


class Citation(AssistantContract):
    passage_id: Text
    claim: Text


class AssistantAnswer(AssistantContract):
    answer: Text
    citations: tuple[Citation, ...] = ()
    limitations: tuple[str, ...] = ()
    follow_up: str | None = None


class AdjustmentCandidate(AssistantContract):
    candidate_id: Text
    kind: Literal["exercise_substitution", "session_adjustment", "week_schedule"]
    label: Text
    summary: Text
    source_version_id: UUID
    source_session_id: UUID | None = None
    source_fingerprint: Text
    changes: dict
    features: dict = Field(default_factory=dict)
    findings: tuple[str, ...] = ()


class CandidateSelection(AssistantContract):
    action: Literal["select", "no_change", "clarify"]
    candidate_id: str | None = None
    rationale: Text
    clarification: str | None = None

    @model_validator(mode="after")
    def validate_selection(self):
        if self.action == "select" and not self.candidate_id:
            raise ValueError("A selected candidate requires an ID")
        if self.action == "clarify" and not self.clarification:
            raise ValueError("Clarification requires a question")
        return self


class AssistantTurnResult(AssistantContract):
    thread_id: UUID
    run_id: UUID
    answer: AssistantAnswer
    proposal_id: UUID | None = None
    action: AssistantAction
    trace: tuple[dict, ...] = ()
    usage: dict = Field(default_factory=dict)


__all__ = [
    "AdjustmentCandidate", "AssistantAction", "AssistantAnswer", "AssistantDecision",
    "AssistantTurnResult", "CandidateSelection", "Citation", "ExerciseView",
    "WeekView", "WorkoutView",
]
