from datetime import date, timedelta
import json
from types import SimpleNamespace

from garmin_training.athlete_state import AthleteStateSnapshot, DateWindow
from garmin_training.joint_schedule import (
    OpenAIScheduleSelector, ScheduleAssignment, ScheduleSelection,
    SchedulableSession, WeekScheduleCandidate, WeekScheduleChoice,
    _best_candidate_combination, cross_week_penalty, same_day_pair_allowed,
)
from garmin_training.workout_architecture import DemandVector


DAY = date(2026, 10, 19)


def _session(category, role, *, quality_kind=None, user_added=False, intensity=None):
    return SchedulableSession(
        session_id=f"{category}:{role}:{intensity}", label=role, category=category,
        role=role, quality_kind=quality_kind, demand=DemandVector(), original_date=DAY,
        user_added=user_added, explicit_intensity=intensity,
    )


def test_same_day_exceptions_are_narrow_and_explicit():
    intervals = _session("run", "quality", quality_kind="intervals")
    tempo = _session("run", "quality", quality_kind="tempo")
    upper = _session("strength", "upper_body_strength")
    lower = _session("strength", "lower_body_strength")
    hyrox = _session("hyrox", "hyrox_conditioning")
    easy_other = _session("other", "other", user_added=True, intensity="very_easy")
    moderate_other = _session("other", "other", user_added=True, intensity="moderate")

    assert same_day_pair_allowed(intervals, upper)
    assert not same_day_pair_allowed(intervals, lower)
    assert same_day_pair_allowed(tempo, upper)
    assert same_day_pair_allowed(hyrox, easy_other)
    assert not same_day_pair_allowed(hyrox, moderate_other)


def test_structured_selector_receives_role_and_demand_without_edit_authority():
    candidate = WeekScheduleCandidate(
        candidate_id="candidate-a", week_start=DAY,
        assignments=(ScheduleAssignment(
            session_id="run-1", scheduled_date=DAY, label="Intervals",
            category="run", role="quality", quality_kind="intervals",
            demand=DemandVector(lower_body_load="high", high_intensity_demand="high"),
        ),), penalty=0,
    )
    selection = ScheduleSelection(choices=(WeekScheduleChoice(
        week_start=DAY, candidate_id=candidate.candidate_id, rationale="Best spacing.",
    ),))

    class Responses:
        kwargs = None

        def create(self, **kwargs):
            self.kwargs = kwargs
            return SimpleNamespace(status="completed", output_text=selection.model_dump_json())

    client = SimpleNamespace(responses=Responses())
    state = AthleteStateSnapshot(
        cutoff_date=DAY,
        history_window=DateWindow(start_date=DAY, end_date=DAY, boundary="local_calendar_date"),
        recovery_window=DateWindow(start_date=DAY, end_date=DAY, boundary="utc_calendar_day"),
        commitment_window=DateWindow(start_date=DAY, end_date=DAY, boundary="local_calendar_date"),
    )
    result = OpenAIScheduleSelector(client=client, model="synthetic").select(
        candidates=((candidate,),), state=state,
    )

    assert result == selection
    payload = json.loads(client.responses.kwargs["input"])
    assignment = payload["weeks"][0][0]["assignments"][0]
    assert assignment["role"] == "quality"
    assert assignment["quality_kind"] == "intervals"
    assert assignment["demand"]["lower_body_load"] == "high"
    assert client.responses.kwargs["store"] is False


def test_four_week_choice_scores_sunday_to_monday_recovery_boundary():
    long = ScheduleAssignment(
        session_id="long", scheduled_date=DAY + timedelta(days=6), label="Long run",
        category="run", role="long",
        demand=DemandVector(lower_body_load="medium", recovery_demand="high"),
    )
    monday_quality = ScheduleAssignment(
        session_id="quality", scheduled_date=DAY + timedelta(days=7), label="Intervals",
        category="run", role="quality", quality_kind="intervals",
        demand=DemandVector(lower_body_load="high", high_intensity_demand="high"),
    )
    tuesday_quality = monday_quality.model_copy(update={"scheduled_date": DAY + timedelta(days=8)})
    first = WeekScheduleCandidate(
        candidate_id="first", week_start=DAY, assignments=(long,), penalty=0,
    )
    monday = WeekScheduleCandidate(
        candidate_id="monday", week_start=DAY + timedelta(days=7),
        assignments=(monday_quality,), penalty=0,
    )
    tuesday = WeekScheduleCandidate(
        candidate_id="tuesday", week_start=DAY + timedelta(days=7),
        assignments=(tuesday_quality,), penalty=1,
    )

    assert cross_week_penalty(first, monday) > 0
    assert cross_week_penalty(first, tuesday) == 0
    assert _best_candidate_combination(((first,), (monday, tuesday))) == (first, tuesday)
