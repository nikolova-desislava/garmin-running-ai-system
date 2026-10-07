"""Small, profile-agnostic contracts for future multi-objective planning.

These models deliberately sit beside the current planner rather than inside
its generation path.  They describe planning concepts that can be introduced
incrementally without changing calendar request semantics, saved plan JSON, or
the PostgreSQL lifecycle.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


NonEmptyText = Annotated[str, Field(strict=True, min_length=1)]
FiniteNumber = Annotated[float, Field(strict=True, allow_inf_nan=False)]
PositiveNumber = Annotated[float, Field(strict=True, gt=0, allow_inf_nan=False)]
Priority = Annotated[int, Field(strict=True, gt=0)]

GoalIntent = Literal["improve", "maintain", "prepare"]
GoalStatus = Literal["active", "paused", "archived"]
TargetComparison = Literal["lt", "lte", "eq", "gte", "gt"]
TrainingPhaseKind = Literal[
    "normal", "build", "deload", "recovery", "peak_taper", "maintenance"
]
ContributionLevel = Literal["primary", "secondary", "incidental"]
BlockRole = Literal["required", "optional"]
ConstraintKind = Literal[
    "fixed_calendar_input",
    "unavailable_date",
    "exact_target",
    "protected_session",
    "completed_session",
    "past_session",
    "schema_integrity",
    "date_capacity",
]
ConstraintScope = Literal["date", "session", "week", "horizon"]
PreferenceKind = Literal["exercise", "template", "domain", "scheduling"]
PreferenceStance = Literal["prefer", "avoid", "allow"]
LoadLevel = Literal[
    "none", "low", "low_to_medium", "medium", "medium_to_high", "high"
]
FatigueCost = Literal["low", "low_to_medium", "medium", "medium_to_high", "high"]
StimulusKey = Literal[
    "aerobic_endurance",
    "threshold",
    "speed",
    "strength",
    "strength_endurance",
    "hypertrophy",
    "power",
    "hyrox_conditioning",
    "technique",
    "mobility",
    "recovery",
]
BodyFocus = Literal["lower_body", "upper_body", "full_body", "unspecified"]


class DomainContract(BaseModel):
    """Shared strictness for planning objects that are safe to snapshot."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class QuantitativeTarget(DomainContract):
    """Optional measurable outcome attached to a goal.

    The metric and unit remain intentionally generic.  A later metric registry
    can add domain-specific validation without creating sport-specific Goal
    subclasses.
    """

    metric: NonEmptyText
    comparison: TargetComparison
    value: FiniteNumber
    unit: NonEmptyText

    @field_validator("metric", "unit", mode="before")
    @classmethod
    def trim_text(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class Goal(DomainContract):
    """A desired outcome, never a weekly workout quota."""

    id: UUID = Field(default_factory=uuid4)
    title: NonEmptyText
    focus_key: NonEmptyText
    intent: GoalIntent
    priority: Priority
    status: GoalStatus = "active"
    target: QuantitativeTarget | None = None
    deadline: date | None = None
    revision: Annotated[int, Field(strict=True, ge=1)] = 1

    @field_validator("title", "focus_key", mode="before")
    @classmethod
    def trim_text(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class GoalSet(DomainContract):
    """An ordered active-goal collection used by future planner snapshots."""

    goals: tuple[Goal, ...] = ()

    @model_validator(mode="after")
    def validate_identity_and_order(self) -> "GoalSet":
        ids = [goal.id for goal in self.goals]
        if len(ids) != len(set(ids)):
            raise ValueError("Goals must have unique IDs")

        active_priorities = [goal.priority for goal in self.goals if goal.status == "active"]
        if len(active_priorities) != len(set(active_priorities)):
            raise ValueError("Active goals must have unique priorities")
        if tuple(sorted(active_priorities)) != tuple(active_priorities):
            raise ValueError("Goals must be ordered by ascending priority")
        if tuple(active_priorities) != tuple(range(1, len(active_priorities) + 1)):
            raise ValueError("Active goals must have contiguous priorities starting at 1")
        return self


class TrainingDomain(DomainContract):
    """A planning/composition domain, separate from calendar activity type."""

    key: NonEmptyText
    label: NonEmptyText
    composer_key: NonEmptyText | None = None
    counting_activity_type: Literal["run", "strength", "dance", "other", "recovery"] | None = None

    @field_validator("key", "label", "composer_key", mode="before")
    @classmethod
    def trim_text(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class TrainingPhase(DomainContract):
    kind: TrainingPhaseKind = "normal"


class PlanningHorizon(DomainContract):
    """Runtime date context; the current UI may continue supplying one week."""

    start: date
    end: date
    as_of: date
    phase: TrainingPhase = Field(default_factory=TrainingPhase)

    @model_validator(mode="after")
    def validate_date_order(self) -> "PlanningHorizon":
        if self.start > self.end:
            raise ValueError("Planning horizon start must not follow its end")
        return self


class CompositionBudget(DomainContract):
    """Optional session envelope used by a future composer."""

    duration_cap_min: PositiveNumber | None = None
    lower_body_load_ceiling: LoadLevel | None = None
    fatigue_cost_ceiling: FatigueCost | None = None
    hard_working_sets_cap: Annotated[int, Field(strict=True, ge=0)] | None = None


class BlockIntent(DomainContract):
    """Requested composition content; it makes no goal-support claim."""

    component_key: NonEmptyText
    role: BlockRole = "required"
    slot: NonEmptyText | None = None

    @field_validator("component_key", "slot", mode="before")
    @classmethod
    def trim_text(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class SessionIntent(DomainContract):
    """The purpose and boundaries of a session before detailed composition."""

    schema_version: Annotated[int, Field(strict=True, ge=1)] = 1
    purpose: NonEmptyText
    anchor_goal_id: UUID | None = None
    domains: tuple[NonEmptyText, ...] = ()
    primary_quality: NonEmptyText
    secondary_qualities: tuple[NonEmptyText, ...] = ()
    # Optional structured vocabulary for the future workout composer.  The
    # existing free-text quality fields stay authoritative for compatibility
    # with running outlooks and older snapshots.
    primary_stimulus: StimulusKey | None = None
    secondary_stimulus: StimulusKey | None = None
    body_focus: BodyFocus = "unspecified"
    blocks: tuple[BlockIntent, ...] = ()
    composition_budget: CompositionBudget = Field(default_factory=CompositionBudget)

    @field_validator("purpose", "primary_quality", mode="before")
    @classmethod
    def trim_text(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def validate_unique_keys(self) -> "SessionIntent":
        for field_name in ("domains", "secondary_qualities"):
            values = getattr(self, field_name)
            if len(values) != len(set(values)):
                raise ValueError(f"{field_name} must not contain duplicates")
        block_keys = [block.component_key for block in self.blocks]
        if len(block_keys) != len(set(block_keys)):
            raise ValueError("Session intent blocks must have unique component keys")
        if self.primary_stimulus is not None and self.secondary_stimulus == self.primary_stimulus:
            raise ValueError("Session intent primary and secondary stimuli must differ")
        return self


class GoalContribution(DomainContract):
    """Categorical, reviewable support derived from composed session content."""

    goal_id: UUID
    level: ContributionLevel
    basis_refs: tuple[NonEmptyText, ...] = ()

    @model_validator(mode="after")
    def validate_basis_refs(self) -> "GoalContribution":
        if len(self.basis_refs) != len(set(self.basis_refs)):
            raise ValueError("Goal contribution basis references must be unique")
        return self


class Constraint(DomainContract):
    """Normalized view of an existing authoritative planning constraint.

    This is an adapter contract, not a generic rule language.  Existing
    services remain responsible for deriving and enforcing constraints.
    """

    kind: ConstraintKind
    source_ref: NonEmptyText
    scope: ConstraintScope
    field: NonEmptyText | None = None
    value: str | int | float | bool | date | None = None

    @field_validator("source_ref", "field", mode="before")
    @classmethod
    def trim_text(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class Preference(DomainContract):
    """Normalized view of a profile preference; it is not a hard constraint."""

    kind: PreferenceKind
    subject: NonEmptyText
    stance: PreferenceStance
    note: NonEmptyText | None = None

    @field_validator("subject", "note", mode="before")
    @classmethod
    def trim_text(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


# Stable vocabulary for the first capability registry.  The values are
# strings so future catalogue additions do not require a new model hierarchy.
TRAINING_QUALITIES = frozenset(
    {
        "strength",
        "hypertrophy",
        "strength_endurance",
        "power",
        "hyrox_conditioning",
        "mobility",
        "technique",
        "aerobic_endurance",
        "threshold",
        "speed",
        "recovery",
    }
)

MOVEMENT_CAPABILITIES = frozenset(
    {
        "squat",
        "hinge",
        "lunge",
        "horizontal_push",
        "vertical_push",
        "horizontal_pull",
        "vertical_pull",
        "carry",
        "rotation",
        "trunk_control",
        "glute_isolation",
    }
)


class Capability(DomainContract):
    key: NonEmptyText
    label: NonEmptyText
    kind: Literal["training_quality", "movement_pattern"]

    @field_validator("key", "label", mode="before")
    @classmethod
    def trim_text(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class GoalCapabilityProfile(DomainContract):
    """Explicit bridge from a goal focus to reusable capabilities."""

    focus_key: NonEmptyText
    required: tuple[NonEmptyText, ...] = ()
    useful: tuple[NonEmptyText, ...] = ()

    @model_validator(mode="after")
    def validate_capability_lists(self) -> "GoalCapabilityProfile":
        if set(self.required) & set(self.useful):
            raise ValueError("A goal capability cannot be both required and useful")
        if len(self.required) != len(set(self.required)) or len(self.useful) != len(set(self.useful)):
            raise ValueError("Goal capability lists must not contain duplicates")
        return self


__all__ = [
    "BlockIntent",
    "BodyFocus",
    "Capability",
    "CompositionBudget",
    "Constraint",
    "ContributionLevel",
    "Goal",
    "GoalCapabilityProfile",
    "GoalIntent",
    "GoalSet",
    "GoalStatus",
    "GoalContribution",
    "MOVEMENT_CAPABILITIES",
    "PlanningHorizon",
    "Preference",
    "QuantitativeTarget",
    "SessionIntent",
    "StimulusKey",
    "TRAINING_QUALITIES",
    "TrainingDomain",
    "TrainingPhase",
]
