"""Regression checks for sourced exercise roles and complete compositions."""
from collections import Counter
import pytest

from garmin_training.assistant_context import _catalog_lookup, _exercise_view
from garmin_training.planning_domain import SessionIntent
from garmin_training.workout_architecture import default_exercise_catalog, ExerciseDefinition
from garmin_training.workout_composer import WorkoutCompositionRequest, compose_workout
from garmin_training.workout_dose_policy import apply_dose_template
from garmin_training.workout_library import load_exercise_catalog


def lower_request(**changes):
    return WorkoutCompositionRequest(
        intent=SessionIntent(
            purpose="Lower strength with a power primer", primary_quality="strength",
            primary_stimulus="strength", secondary_stimulus="power", body_focus="lower_body",
        ),
        preferred_archetype_key="lower_body", minimum_exercises=5, **changes,
    )


def test_every_supported_exercise_has_explicit_distinct_roles_and_sources():
    raw = load_exercise_catalog()
    catalog = default_exercise_catalog()
    assert len(catalog) == len(raw["exercises"]) == 34
    for item in catalog.values():
        assert item.primary_muscles and item.muscle_notes and item.movement_family
        assert not set(item.primary_muscles) & set(item.supporting_muscles)
        assert set(item.muscle_tags) == set(item.primary_muscles + item.supporting_muscles)
        assert not {"hip", "knee", "ankle", "grip", "trunk"} & set(item.muscle_tags)
        assert item.muscle_source_refs
        assert all(ref.startswith("https://") for ref in item.muscle_source_refs)


def test_exercise_specific_roles_reach_assistant_and_unknown_names_stay_unknown():
    lookup = _catalog_lookup()
    shin = _exercise_view({"name": "Tibialis raise"}, lookup)
    calf = _exercise_view({"name": "Calf raise"}, lookup)
    assert shin.primary_muscles == ("tibialis_anterior",)
    assert calf.primary_muscles == ("calves",)
    assert shin.muscle_source_refs and shin.muscle_notes
    assert _exercise_view({"name": "Unspecified custom calf drill"}, lookup).primary_muscles == ()
    catalog = default_exercise_catalog()
    assert "quadriceps" not in catalog["single_leg_romanian_deadlift"].primary_muscles
    assert "quadriceps" in catalog["row_erg"].primary_muscles
    assert "chest" not in catalog["overhead_press"].primary_muscles


def test_old_frozen_exercise_payload_does_not_invent_primary_roles():
    payload = default_exercise_catalog()["romanian_deadlift"].model_dump()
    for field in (
        "primary_muscles", "supporting_muscles", "muscle_notes",
        "muscle_source_refs", "movement_family",
    ):
        payload.pop(field)
    old = ExerciseDefinition.model_validate(payload)
    assert old.primary_muscles == () and old.movement_family is None
    assert old.muscle_tags == tuple(payload["muscle_tags"])


def test_multiple_preferred_jumps_select_one_complete_primer_before_lifts():
    composition = compose_workout(lower_request(
        preferred_exercise_keys=("box_jump", "pogo_hop", "explosive_lunge"),
    ))
    jumps = [e for e in composition.exercise_definitions if "plyometric" in e.movement_patterns]
    assert len(jumps) == 1 and jumps[0].exercise_key == "box_jump"
    assert len(composition.exercise_definitions) == 5
    result = apply_dose_template(composition, "strength_support")
    assert not any(f.code == "dose_template_rule_missing" for f in result.findings)
    assert [block.block_key for block in result.dose.blocks][:2] == ["warm_up", "power_primer"]
    items = [item for block in result.dose.blocks for item in block.items]
    assert items[0].exercise_key == "box_jump"
    assert items[0].sets.value == 3 and items[0].repetitions.value == 5
    assert all(item.classification != "unknown" for item in items)
    assert all(item.sets is not None for item in items)


def test_unavailable_primer_does_not_reintroduce_an_excluded_exercise():
    composition = compose_workout(lower_request(
        preferred_exercise_keys=("pogo_hop", "explosive_lunge"),
        excluded_exercise_keys=("box_jump",),
    ))
    assert "box_jump" not in composition.candidate.exercise_keys
    assert "pogo_hop" in composition.candidate.exercise_keys
    result = apply_dose_template(composition, "strength_support")
    assert not any(f.code == "dose_template_rule_missing" for f in result.findings)


def test_upper_support_does_not_select_both_vertical_pulls():
    composition = compose_workout(WorkoutCompositionRequest(
        intent=SessionIntent(
            purpose="Upper strength", primary_quality="strength",
            primary_stimulus="strength", body_focus="upper_body",
        ),
        preferred_archetype_key="upper_body", minimum_exercises=5,
        preferred_exercise_keys=("lat_pulldown", "pull_up"),
    ))
    families = Counter(e.movement_family for e in composition.exercise_definitions)
    assert families["vertical_pull"] == 1
    assert len(composition.exercise_definitions) >= 5
    assert not any(f.code == "dose_template_rule_missing"
                   for f in apply_dose_template(composition, "upper_body_strength").findings)


def test_lunge_station_does_not_acquire_second_lunge_and_hinge_rotation_stays_distinct():
    composition = compose_workout(WorkoutCompositionRequest(
        intent=SessionIntent(
            purpose="HYROX support", primary_quality="strength_endurance",
            primary_stimulus="strength_endurance", body_focus="full_body",
        ),
        preferred_archetype_key="hyrox", blueprint_key="hyrox_strength_station",
        minimum_exercises=5, preferred_exercise_keys=("walking_lunge", "reverse_lunge"),
    ))
    assert sum(e.movement_family == "lunge" for e in composition.exercise_definitions) == 1
    assert len(composition.exercise_definitions) == 5
    lower = compose_workout(lower_request(rotation_index=1, rotation_slots=("lower_hip_extension",)))
    assert sum(e.movement_family == "hinge" for e in lower.exercise_definitions) == 1
    assert "lower_hip_extension" in lower.slot_assignments


def test_missing_dose_is_blocking_even_for_external_compositions():
    composition = compose_workout(lower_request(preferred_exercise_keys=("box_jump",)))
    catalog = default_exercise_catalog()
    keys = (*composition.candidate.exercise_keys, "pogo_hop")
    external = composition.model_copy(update={
        "candidate": composition.candidate.model_copy(update={"exercise_keys": keys}),
        "exercise_definitions": (*composition.exercise_definitions, catalog["pogo_hop"]),
    })
    result = apply_dose_template(external, "strength_support")
    assert any(f.code == "dose_template_rule_missing" and f.severity == "blocking"
               for f in result.findings)


@pytest.mark.parametrize("blueprint,template,stimulus", [
    ("hyrox_conditioning", "hyrox_conditioning", "hyrox_conditioning"),
    ("hyrox_strength_station", "hyrox_station_support", "strength_endurance"),
])
def test_hyrox_erg_and_strength_support_have_work_per_set(blueprint, template, stimulus):
    composition = compose_workout(WorkoutCompositionRequest(
        intent=SessionIntent(
            purpose="HYROX with explicit station work", primary_quality=stimulus,
            primary_stimulus=stimulus, body_focus="full_body",
        ),
        preferred_archetype_key="hyrox", blueprint_key=blueprint,
        minimum_exercises=5, preferred_exercise_keys=("ski_erg",),
    ))
    result = apply_dose_template(composition, template)
    assert not any(f.code == "dose_template_rule_missing" for f in result.findings)
    items = [item for block in result.dose.blocks for item in block.items]
    assert all(any(getattr(item, f) is not None for f in ("repetitions", "duration", "distance"))
               for item in items)
    erg = next(item for item in items if item.exercise_key == "ski_erg")
    assert erg.distance.value == 250
