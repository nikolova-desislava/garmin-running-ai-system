"""Minimal Streamlit editor for persisted structured goals."""

from __future__ import annotations

from datetime import date
from uuid import UUID

import streamlit as st
from pydantic import ValidationError

from garmin_training.goals import (
    GoalRevisionConflictError,
    create_goal,
    list_goals,
    reorder_active_goals,
    update_goal,
)
from garmin_training.planning_domain import Goal, QuantitativeTarget
from garmin_training.ui.state import refresh


INTENTS = ("improve", "maintain", "prepare")
STATUSES = ("active", "paused", "archived")
COMPARISONS = ("lt", "lte", "eq", "gte", "gt")


def _target_from_form(enabled, metric, comparison, value, unit):
    if not enabled:
        return None
    return QuantitativeTarget(metric=metric, comparison=comparison, value=value, unit=unit)


def _save_error(error: Exception) -> None:
    if isinstance(error, ValidationError):
        for detail in error.errors():
            st.error(detail["msg"].removeprefix("Value error, "))
    else:
        st.error(str(error))


def render_goals(session_factory):
    with session_factory() as session:
        goals = list_goals(session)

    active = [goal for goal in goals if goal.status == "active"]
    paused = [goal for goal in goals if goal.status == "paused"]
    archived = [goal for goal in goals if goal.status == "archived"]
    with st.expander("Structured goals"):
        if not goals:
            st.info("No structured goals configured yet. Add one here or run the reviewed seed script.")
        else:
            st.caption(f"Active: {len(active)} · Paused: {len(paused)} · Archived: {len(archived)}")
            for goal in goals:
                deadline = f" · due {goal.deadline}" if goal.deadline else ""
                target = f" · {goal.target.metric} {goal.target.comparison} {goal.target.value:g} {goal.target.unit}" if goal.target else ""
                st.write(f"{goal.priority}. {goal.title} · `{goal.status}` · `{goal.focus_key}`{deadline}{target}")

        if len(active) > 1:
            with st.form("goal_reorder_form"):
                positions = {
                    goal.id: st.number_input(
                        f"Priority · {goal.title}", min_value=1, max_value=len(active),
                        value=goal.priority, step=1, key=f"goal_position_{goal.id}",
                    )
                    for goal in active
                }
                reorder = st.form_submit_button("Normalize active priorities")
            if reorder:
                try:
                    if len(set(positions.values())) != len(active):
                        raise ValueError("Active priorities must be unique.")
                    ordered = [goal_id for goal_id, _ in sorted(positions.items(), key=lambda item: item[1])]
                    with session_factory.begin() as session:
                        reorder_active_goals(session, ordered)
                except Exception as error:
                    _save_error(error)
                else:
                    refresh("Active goal priorities normalized to 1..N.")

        with st.form("add_goal_form"):
            st.markdown("**Add goal**")
            title = st.text_input("Goal title", key="new_goal_title")
            focus_key = st.text_input("Focus key", key="new_goal_focus_key")
            intent = st.selectbox("Intent", INTENTS, key="new_goal_intent")
            status = st.selectbox("Status", STATUSES[:2], key="new_goal_status")
            priority = st.number_input("Priority", min_value=1, value=len(active) + 1, step=1, key="new_goal_priority")
            has_target = st.checkbox("Add quantitative target", key="new_goal_has_target")
            target_columns = st.columns(4)
            metric = target_columns[0].text_input("Metric", key="new_goal_metric")
            comparison = target_columns[1].selectbox("Comparison", COMPARISONS, key="new_goal_comparison")
            value = target_columns[2].number_input("Target value", value=0.0, key="new_goal_value")
            unit = target_columns[3].text_input("Unit", key="new_goal_unit")
            has_deadline = st.checkbox("Add deadline", key="new_goal_has_deadline")
            deadline = st.date_input("Deadline", value=date.today(), key="new_goal_deadline")
            submitted = st.form_submit_button("Add goal")
        if submitted:
            try:
                goal = Goal(
                    title=title, focus_key=focus_key, intent=intent, priority=priority, status=status,
                    target=_target_from_form(has_target, metric, comparison, value, unit),
                    deadline=deadline if has_deadline else None,
                )
                with session_factory.begin() as session:
                    create_goal(session, goal)
            except Exception as error:
                _save_error(error)
            else:
                refresh("Goal added.")

        for goal in goals:
            with st.expander(f"Edit · {goal.title}"):
                with st.form(f"edit_goal_{goal.id}"):
                    title = st.text_input("Title", value=goal.title, key=f"title_{goal.id}")
                    focus_key = st.text_input("Focus key", value=goal.focus_key, key=f"focus_{goal.id}")
                    intent = st.selectbox("Intent", INTENTS, index=INTENTS.index(goal.intent), key=f"intent_{goal.id}")
                    status = st.selectbox("Status", STATUSES, index=STATUSES.index(goal.status), key=f"status_{goal.id}")
                    priority = st.number_input("Priority", min_value=1, value=goal.priority, step=1, key=f"priority_{goal.id}")
                    has_target = st.checkbox("Quantitative target", value=goal.target is not None, key=f"has_target_{goal.id}")
                    target = goal.target
                    columns = st.columns(4)
                    metric = columns[0].text_input("Metric", value=target.metric if target else "", key=f"metric_{goal.id}")
                    comparison = columns[1].selectbox("Comparison", COMPARISONS, index=COMPARISONS.index(target.comparison) if target else 0, key=f"comparison_{goal.id}")
                    value = columns[2].number_input("Target value", value=target.value if target else 0.0, key=f"value_{goal.id}")
                    unit = columns[3].text_input("Unit", value=target.unit if target else "", key=f"unit_{goal.id}")
                    has_deadline = st.checkbox("Deadline", value=goal.deadline is not None, key=f"has_deadline_{goal.id}")
                    deadline = st.date_input("Deadline", value=goal.deadline or date.today(), key=f"deadline_{goal.id}")
                    submitted = st.form_submit_button("Save goal")
                if submitted:
                    try:
                        new_target = _target_from_form(has_target, metric, comparison, value, unit)
                        with session_factory.begin() as session:
                            update_goal(
                                session, UUID(str(goal.id)), expected_revision=goal.revision,
                                title=title, focus_key=focus_key, intent=intent, priority=priority,
                                status=status, target=new_target, deadline=deadline if has_deadline else None,
                            )
                    except GoalRevisionConflictError as error:
                        st.error(str(error))
                    except Exception as error:
                        _save_error(error)
                    else:
                        refresh("Goal updated.")
