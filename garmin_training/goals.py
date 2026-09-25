"""Persistence and transaction-scoped services for structured goals."""

from __future__ import annotations

from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from garmin_training.db.models import TrainingGoal
from garmin_training.planning_domain import Goal, GoalSet, QuantitativeTarget


class GoalNotFoundError(ValueError):
    pass


class GoalRevisionConflictError(ValueError):
    pass


_UNSET = object()


def _target_json(target: QuantitativeTarget | dict[str, Any] | None) -> dict[str, Any] | None:
    if target is None:
        return None
    value = QuantitativeTarget.model_validate(target)
    return value.model_dump(mode="json")


def _row_to_goal(row: TrainingGoal) -> Goal:
    return Goal(
        id=row.id,
        title=row.title,
        focus_key=row.focus_key,
        intent=row.intent,
        priority=row.priority,
        status=row.status,
        target=QuantitativeTarget.model_validate(row.target) if row.target is not None else None,
        deadline=row.deadline,
        revision=row.revision,
    )


def _goal_row(goal: Goal, *, priority: int | None = None) -> TrainingGoal:
    return TrainingGoal(
        id=goal.id,
        title=goal.title,
        focus_key=goal.focus_key,
        intent=goal.intent,
        priority=priority if priority is not None else goal.priority,
        status=goal.status,
        target=_target_json(goal.target),
        deadline=goal.deadline,
        revision=goal.revision,
    )


def _active_rows(session: Session) -> list[TrainingGoal]:
    rows = list(session.scalars(select(TrainingGoal).where(TrainingGoal.status == "active")))
    return sorted(rows, key=lambda row: (row.priority, str(row.id)))


def _stage_priorities(session: Session, rows: list[TrainingGoal]) -> dict[UUID, int]:
    original = {row.id: row.priority for row in rows}
    if not rows:
        return original
    base = max(original.values(), default=0) + len(rows) + 1000
    for offset, row in enumerate(rows):
        row.priority = base + offset
    session.flush()
    return original


def _normalize_active_priorities(
    session: Session,
    ordered: list[TrainingGoal],
    *,
    revision_exclusions: set[UUID] | None = None,
) -> None:
    """Assign active priorities 1..N without transient unique-index clashes."""

    exclusions = revision_exclusions or set()
    original = _stage_priorities(session, ordered)
    for priority, row in enumerate(ordered, start=1):
        row.priority = priority
    for row in ordered:
        if row.id not in exclusions and original.get(row.id) != row.priority:
            row.revision += 1
    session.flush()


def _insert_at(rows: list[TrainingGoal], row: TrainingGoal, requested_priority: int) -> list[TrainingGoal]:
    position = max(0, min(requested_priority - 1, len(rows)))
    return [*rows[:position], row, *rows[position:]]


def list_goals(session: Session, *, include_archived: bool = True) -> tuple[Goal, ...]:
    rows = list(session.scalars(select(TrainingGoal)))
    if not include_archived:
        rows = [row for row in rows if row.status != "archived"]
    status_order = {"active": 0, "paused": 1, "archived": 2}
    rows.sort(key=lambda row: (status_order[row.status], row.priority, str(row.id)))
    return GoalSet(goals=tuple(_row_to_goal(row) for row in rows)).goals


def active_goals(session: Session) -> tuple[Goal, ...]:
    return tuple(goal for goal in list_goals(session, include_archived=False) if goal.status == "active")


def get_goal(session: Session, goal_id: UUID) -> Goal | None:
    row = session.get(TrainingGoal, goal_id)
    return _row_to_goal(row) if row is not None else None


def require_goal(session: Session, goal_id: UUID) -> Goal:
    goal = get_goal(session, goal_id)
    if goal is None:
        raise GoalNotFoundError(f"Goal not found: {goal_id}")
    return goal


def require_goal_state(session: Session) -> None:
    if session.scalar(select(func.count()).select_from(TrainingGoal)) == 0:
        raise ValueError(
            "No structured goals are configured. Run scripts/seed_structured_goals.py "
            "or add a goal before generating a plan."
        )


def create_goal(session: Session, goal: Goal) -> Goal:
    if goal.revision != 1:
        raise ValueError("New goals must start at revision 1")
    existing = _active_rows(session)
    if goal.status == "active":
        # Start outside the active range, then normalize after the row exists.
        row = _goal_row(goal, priority=max((item.priority for item in existing), default=0) + len(existing) + 1)
        session.add(row)
        session.flush()
        _normalize_active_priorities(
            session,
            _insert_at(existing, row, goal.priority),
            revision_exclusions={row.id},
        )
    else:
        row = _goal_row(goal)
        session.add(row)
        session.flush()
    return _row_to_goal(row)


def update_goal(
    session: Session,
    goal_id: UUID,
    *,
    expected_revision: int | None = None,
    title: str | object = _UNSET,
    focus_key: str | object = _UNSET,
    intent: str | object = _UNSET,
    priority: int | object = _UNSET,
    status: str | object = _UNSET,
    target: QuantitativeTarget | dict[str, Any] | None | object = _UNSET,
    deadline: date | None | object = _UNSET,
) -> Goal:
    row = session.get(TrainingGoal, goal_id)
    if row is None:
        raise GoalNotFoundError(f"Goal not found: {goal_id}")
    if expected_revision is not None and row.revision != expected_revision:
        raise GoalRevisionConflictError(
            f"Goal {goal_id} changed from revision {expected_revision}; reload before saving."
        )

    desired_status = row.status if status is _UNSET else status
    desired_priority = row.priority if priority is _UNSET else priority
    updated = Goal(
        id=row.id,
        title=row.title if title is _UNSET else title,
        focus_key=row.focus_key if focus_key is _UNSET else focus_key,
        intent=row.intent if intent is _UNSET else intent,
        priority=desired_priority,
        status=desired_status,
        target=QuantitativeTarget.model_validate(row.target) if target is _UNSET and row.target is not None
        else (None if target is _UNSET else target),
        deadline=row.deadline if deadline is _UNSET else deadline,
        revision=row.revision + 1,
    )

    was_active = row.status == "active"
    will_be_active = updated.status == "active"
    current_active = _active_rows(session)
    active_others = [item for item in current_active if item.id != row.id]
    if was_active or will_be_active:
        if was_active or will_be_active:
            stage_rows = [*current_active]
            if will_be_active and not was_active:
                stage_rows.append(row)
            _stage_priorities(session, stage_rows)

        row.title = updated.title
        row.focus_key = updated.focus_key
        row.intent = updated.intent
        row.target = _target_json(updated.target)
        row.deadline = updated.deadline
        row.revision = updated.revision
        row.status = updated.status
        session.flush()

        if will_be_active:
            ordered = _insert_at(active_others, row, updated.priority)
            _normalize_active_priorities(session, ordered, revision_exclusions={row.id})
        else:
            _normalize_active_priorities(session, active_others, revision_exclusions=set())
    else:
        row.title = updated.title
        row.focus_key = updated.focus_key
        row.intent = updated.intent
        row.priority = updated.priority
        row.status = updated.status
        row.target = _target_json(updated.target)
        row.deadline = updated.deadline
        row.revision = updated.revision
        session.flush()
    return _row_to_goal(row)


def reorder_active_goals(session: Session, ordered_ids: list[UUID] | tuple[UUID, ...]) -> tuple[Goal, ...]:
    current = _active_rows(session)
    expected = [row.id for row in current]
    supplied = list(ordered_ids)
    if len(supplied) != len(set(supplied)) or set(supplied) != set(expected):
        raise ValueError("Reordering must include every active goal exactly once")
    rows = {row.id: row for row in current}
    _normalize_active_priorities(session, [rows[goal_id] for goal_id in supplied])
    return active_goals(session)


def pause_goal(session: Session, goal_id: UUID, *, expected_revision: int | None = None) -> Goal:
    return update_goal(session, goal_id, expected_revision=expected_revision, status="paused")


def archive_goal(session: Session, goal_id: UUID, *, expected_revision: int | None = None) -> Goal:
    return update_goal(session, goal_id, expected_revision=expected_revision, status="archived")


__all__ = [
    "GoalNotFoundError",
    "GoalRevisionConflictError",
    "active_goals",
    "archive_goal",
    "create_goal",
    "get_goal",
    "list_goals",
    "pause_goal",
    "reorder_active_goals",
    "require_goal",
    "require_goal_state",
    "update_goal",
]
