from __future__ import annotations

"""Contracts for table joins and FIT-derived run classification.

These tests protect the one-row-per-run contract across cleaned runs,
FIT labels, modeling rows, and feature rows without depending on exact
numbers of activities.
"""

import pandas as pd


RUN_TYPES = {"continuous", "interval_like"}


def test_fit_classification_covers_all_cleaned_runs(processed: dict[str, pd.DataFrame]) -> None:
    clean_run_ids = set(processed["runs_clean"]["activityId"])
    classified_run_ids = set(processed["runs_fit_classified_review"]["activityId"])

    assert classified_run_ids == clean_run_ids


def test_modeling_and_feature_tables_preserve_run_rows(processed: dict[str, pd.DataFrame]) -> None:
    modeling_ids = set(processed["running_modeling_table"]["activityId"])
    feature_ids = set(processed["running_features_table"]["activityId"])
    clean_run_ids = set(processed["runs_clean"]["activityId"])

    assert modeling_ids == clean_run_ids
    assert feature_ids == modeling_ids
    assert len(processed["running_features_table"]) == len(processed["running_modeling_table"])


def test_run_type_fit_values_and_flags_are_consistent(processed: dict[str, pd.DataFrame]) -> None:
    classified = processed["runs_fit_classified_review"].copy()

    assert set(classified["run_type_fit"].dropna().unique()) <= RUN_TYPES
    assert classified["run_type_fit"].notna().all()

    interval_mask = classified["is_interval_like_fit"].astype(bool)
    assert classified.loc[interval_mask, "run_type_fit"].eq("interval_like").all()
    assert classified.loc[~interval_mask, "run_type_fit"].eq("continuous").all()


def test_model_candidate_flags_match_run_type(processed: dict[str, pd.DataFrame]) -> None:
    modeling = processed["running_modeling_table"].copy()

    continuous_mask = modeling["run_type_fit"].eq("continuous")
    assert modeling["is_continuous_model_candidate"].astype(bool).equals(continuous_mask)

    interval_mask = modeling["run_type_fit"].eq("interval_like")
    assert modeling["is_interval_like_fit"].astype(bool).equals(interval_mask)
