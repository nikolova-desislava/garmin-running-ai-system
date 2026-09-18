from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml


WORKOUT_LIBRARY_DIR = Path("knowledge/workout_library")
RUNNING_LIBRARY_PATH = WORKOUT_LIBRARY_DIR / "running_workouts.yaml"
STRENGTH_HYROX_LIBRARY_PATH = WORKOUT_LIBRARY_DIR / "strength_hyrox_workouts.yaml"


def load_yaml(path: Path) -> dict[str, Any]:
    return yaml.safe_load(path.read_text())


def load_running_workouts(path: Path = RUNNING_LIBRARY_PATH) -> dict[str, Any]:
    return load_yaml(path)


def load_strength_hyrox_workouts(path: Path = STRENGTH_HYROX_LIBRARY_PATH) -> dict[str, Any]:
    return load_yaml(path)


def load_workout_libraries() -> dict[str, dict[str, Any]]:
    return {
        "running_workouts": load_running_workouts(),
        "strength_hyrox_workouts": load_strength_hyrox_workouts(),
    }


def _items_for_library(library: dict[str, Any]) -> list[dict[str, Any]]:
    if "workouts" in library:
        return library["workouts"]
    if "session_templates" in library:
        return library["session_templates"]
    return []


def list_library_items(library: dict[str, Any]) -> list[dict[str, Any]]:
    return list(_items_for_library(library))


def get_library_item(library: dict[str, Any], item_id: str) -> dict[str, Any]:
    for item in _items_for_library(library):
        if item.get("id") == item_id:
            return item
    raise KeyError(f"Workout library item not found: {item_id}")


def list_items_by_lower_body_load(
    library: dict[str, Any],
    lower_body_load: str,
) -> list[dict[str, Any]]:
    return [
        item
        for item in _items_for_library(library)
        if item.get("lower_body_load") == lower_body_load
    ]


def list_items_by_category(
    library: dict[str, Any],
    category: str,
) -> list[dict[str, Any]]:
    return [
        item
        for item in _items_for_library(library)
        if item.get("category") == category
    ]


def get_component(library: dict[str, Any], component_id: str) -> dict[str, Any]:
    for component in library.get("components", []):
        if component.get("id") == component_id:
            return component
    raise KeyError(f"Workout component not found: {component_id}")


def list_components_for_slot(
    library: dict[str, Any],
    slot_id: str,
) -> list[dict[str, Any]]:
    return [
        component
        for component in library.get("components", [])
        if slot_id in component.get("allowed_slots", [])
    ]


def get_variant(item: dict[str, Any], variant_id: str) -> dict[str, Any]:
    for variant in item.get("variants", []):
        if variant.get("id") == variant_id:
            return variant
    raise KeyError(f"Workout variant not found: {variant_id}")
