"""Strict contracts shared by the planning assistant, UI, and evaluations."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from garmin_training.athlete_state import FutureCommitment
from garmin_training.weekly_targets import WeeklyTargets
from garmin_training.weekly_validation import WeekValidationResult


Text = Annotated[str, Field(strict=True, min_length=1)]
AssistantAction = Literal[
    "explain_workout", "answer_evidence", "inspect_week", "propose_substitution",
    "propose_session_adjustment", "propose_week_schedule", "symptom_guidance", "boundary", "clarify",
]
AssistantIntent = Literal[
    "explain_workout", "answer_evidence", "inspect_week", "propose_substitution",
    "propose_session_adjustment", "propose_week_schedule", "symptom_guidance",
]
PlanningBasis = Literal[
    "evidence_supported_principle", "evidence_informed_application", "application_heuristic",
    "user_preference", "deterministic_calculation", "constraint", "unknown",
]
ConversationFactKey = Literal[
    "request_goal", "target_workout", "can_walk_normally", "swelling", "sudden_injury",
    "pain_at_rest", "pain_during_daily_activity", "symptom_location", "triggering_movement",
    "severity_description", "equipment_issue", "time_available", "fatigue_description",
    "symptom_disposition",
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
    primary_muscles: tuple[str, ...] = ()
    supporting_muscles: tuple[str, ...] = ()
    muscle_notes: str | None = None
    muscle_source_refs: tuple[str, ...] = ()
    movement_family: str | None = None
    goal_tags: tuple[str, ...] = ()
    combine_with: tuple[str, ...] = ()
    demand: dict = Field(default_factory=dict)
    catalogue_source: str | None = None
    explanation: dict = Field(default_factory=dict)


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


class PlanningClaim(AssistantContract):
    claim_id: Text
    statement: Text
    basis: PlanningBasis
    evidence_refs: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()
    scope: Literal["workout", "week", "progression"] = "workout"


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
    calendar_request_id: UUID | None = None
    completed: bool = False
    outcome: dict | None = None
    source_refs: tuple[str, ...]
    rationale: WorkoutRationale = WorkoutRationale()
    planning_claims: tuple[PlanningClaim, ...] = ()
    explanation: dict = Field(default_factory=dict)


class WeekView(AssistantContract):
    week_start: date
    week_end: date
    as_of: date | None = None
    plan_version_id: UUID | None = None
    plan_focus: str | None = None
    workouts: tuple[WorkoutView, ...] = ()
    goals: tuple[dict, ...] = ()
    saved_goals: tuple[dict, ...] = ()
    weekly_targets: WeeklyTargets | None = None
    calendar_validation: WeekValidationResult | None = None
    future_commitments: tuple[FutureCommitment, ...] = ()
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
    planning_claims: tuple[PlanningClaim, ...] = ()


class ConversationFact(AssistantContract):
    key: ConversationFactKey
    value: str | bool | float


class ConversationMemory(AssistantContract):
    intent: AssistantAction | None = None
    facts: tuple[ConversationFact, ...] = ()
    asked_slots: tuple[ConversationFactKey, ...] = ()
    clarification_rounds: int = Field(default=0, ge=0, le=20)

    def fact_map(self) -> dict[str, str | bool | float]:
        return {item.key: item.value for item in self.facts}


class AssistantDecision(AssistantContract):
    action: AssistantAction
    evidence_query: str | None = None
    target_exercise: str | None = None
    requested_equipment: tuple[str, ...] = ()
    adjustment_reason: Literal["equipment", "preference", "limited_time", "ordinary_fatigue"] | None = None
    clarification: str | None = None
    clarification_for: AssistantIntent | None = None
    fact_updates: tuple[ConversationFact, ...] = ()
    clarification_slots: tuple[ConversationFactKey, ...] = ()

    @model_validator(mode="after")
    def validate_decision(self):
        if self.action == "clarify" and not self.clarification:
            raise ValueError("A clarification action requires a question")
        if self.action == "boundary" and not self.clarification:
            raise ValueError("A boundary response requires an explanation")
        if self.action == "clarify" and not self.clarification_slots:
            raise ValueError("A clarification action requires unresolved fact slots")
        if self.action == "clarify" and not self.clarification_for:
            raise ValueError("A clarification action requires the intended action")
        if self.action == "propose_substitution" and not self.target_exercise:
            raise ValueError("Exercise substitution requires a target exercise")
        if self.action == "propose_session_adjustment" and not self.adjustment_reason:
            raise ValueError("Session adjustment requires a supported reason")
        return self


class ExplanationFact(AssistantContract):
    key: Literal["request_goal", "target_workout"]
    value: str


class ExplanationDecision(AssistantContract):
    """Active router schema. Legacy actions remain readable, never executable."""

    action: Literal["explain_workout", "answer_evidence", "inspect_week", "boundary", "clarify"]
    evidence_query: str | None = None
    clarification: str | None = None
    clarification_for: Literal["explain_workout", "answer_evidence", "inspect_week"] | None = None
    fact_updates: tuple[ExplanationFact, ...] = ()
    clarification_slots: tuple[Literal["request_goal", "target_workout"], ...] = ()

    @model_validator(mode="after")
    def validate_route(self):
        AssistantDecision.model_validate(self.model_dump())
        return self


class Citation(AssistantContract):
    passage_id: Text
    claim: Text
    supporting_excerpt: str | None = None


class AssistantSection(AssistantContract):
    kind: Literal["recommendation", "plan_facts", "reasoning", "evidence", "limitations", "steps"]
    heading: Text
    content: Text


class AssistantAnswer(AssistantContract):
    answer: Text
    response_type: Literal[
        "workout_explanation", "progression_explanation", "evidence_answer", "plan_audit",
        "workout_adjustment", "execution_guidance", "clarification", "general",
    ] = "general"
    headline: str | None = None
    sections: tuple[AssistantSection, ...] = ()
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
    evidence_trail: dict = Field(default_factory=dict)


__all__ = [
    "AdjustmentCandidate", "AssistantAction", "AssistantAnswer", "AssistantDecision", "AssistantIntent",
    "AssistantSection", "AssistantTurnResult", "CandidateSelection", "Citation",
    "ConversationFact", "ConversationFactKey", "ConversationMemory", "ExerciseView",
    "PlanningBasis", "PlanningClaim", "WeekView", "WorkoutView",
]
