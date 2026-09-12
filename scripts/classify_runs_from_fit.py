from __future__ import annotations

import struct
import zipfile
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


PROCESSED = Path("data/processed")
UPLOADED_ZIP = Path("data/DI_CONNECT/DI-Connect-Uploaded-Files/UploadedFiles_0-_Part1.zip")

FIT_EPOCH = datetime(1989, 12, 31, tzinfo=timezone.utc)

SPORTS = {
    1: "running",
    2: "cycling",
    4: "fitness_equipment",
    5: "swimming",
    9: "walking",
    10: "cross_country_skiing",
    15: "hiking",
    17: "transition",
    20: "training",
    24: "stand_up_paddleboarding",
    37: "hiit",
}

SUB_SPORTS = {
    0: "generic",
    1: "treadmill",
    6: "trail",
    7: "track",
    17: "indoor_cycling",
    18: "elliptical",
    19: "stair_climbing",
    25: "lap_swimming",
    31: "cardio_training",
    39: "strength_training",
    40: "warm_up",
    41: "match",
    51: "indoor_running",
    53: "breathwork",
    58: "hiit",
}

BASE_TYPES = {
    0x00: ("enum", 1, None),
    0x01: ("sint8", 1, "b"),
    0x02: ("uint8", 1, "B"),
    0x83: ("sint16", 2, "h"),
    0x84: ("uint16", 2, "H"),
    0x85: ("sint32", 4, "i"),
    0x86: ("uint32", 4, "I"),
    0x07: ("string", 1, None),
    0x88: ("float32", 4, "f"),
    0x89: ("float64", 8, "d"),
    0x0A: ("uint8z", 1, "B"),
    0x8B: ("uint16z", 2, "H"),
    0x8C: ("uint32z", 4, "I"),
    0x0D: ("byte", 1, "B"),
    0x8E: ("sint64", 8, "q"),
    0x8F: ("uint64", 8, "Q"),
    0x90: ("uint64z", 8, "Q"),
}

INVALID_VALUES = {
    "enum": 0xFF,
    "sint8": 0x7F,
    "uint8": 0xFF,
    "sint16": 0x7FFF,
    "uint16": 0xFFFF,
    "sint32": 0x7FFFFFFF,
    "uint32": 0xFFFFFFFF,
    "uint8z": 0x00,
    "uint16z": 0x0000,
    "uint32z": 0x00000000,
    "sint64": 0x7FFFFFFFFFFFFFFF,
    "uint64": 0xFFFFFFFFFFFFFFFF,
    "uint64z": 0x0000000000000000,
}

FIELD_NAMES = {
    18: {
        253: "timestamp",
        2: "start_time",
        5: "sport",
        6: "sub_sport",
        7: "total_elapsed_time",
        8: "total_timer_time",
        9: "total_distance",
        14: "avg_speed",
        15: "max_speed",
        16: "avg_heart_rate",
        17: "max_heart_rate",
        21: "total_ascent",
        22: "total_descent",
    },
    19: {
        253: "timestamp",
        2: "start_time",
        7: "total_elapsed_time",
        8: "total_timer_time",
        9: "total_distance",
        13: "avg_speed",
        14: "max_speed",
        15: "avg_heart_rate",
        16: "max_heart_rate",
        21: "total_ascent",
        22: "total_descent",
    },
    20: {
        253: "timestamp",
        0: "position_lat",
        1: "position_long",
        2: "altitude",
        3: "heart_rate",
        4: "cadence",
        5: "distance",
        6: "speed",
        13: "temperature",
        73: "enhanced_speed",
        78: "enhanced_altitude",
    },
}


@dataclass
class FieldDef:
    num: int
    size: int
    base_type: int
    name: str
    fmt: str | None
    type_name: str


@dataclass
class LocalDef:
    global_msg: int
    endian: str
    fields: list[FieldDef]


def fit_time(value: Any) -> datetime | None:
    if pd.isna(value):
        return None
    try:
        return FIT_EPOCH + timedelta(seconds=int(value))
    except Exception:
        return None


def scaled(global_msg: int, name: str, value: Any) -> Any:
    if value is None:
        return None
    if name in {"timestamp", "start_time"}:
        return fit_time(value)
    if name in {"total_elapsed_time", "total_timer_time"}:
        return value / 1000
    if name in {"total_distance", "distance"}:
        return value / 100
    if name in {"speed", "enhanced_speed", "avg_speed", "max_speed"}:
        return value / 1000
    if name == "altitude":
        return value / 5 - 500
    if name == "enhanced_altitude":
        return value / 5 - 500
    return value


def read_field(payload: bytes, field: FieldDef, endian: str) -> Any:
    if field.type_name == "string":
        return payload.split(b"\x00", 1)[0].decode("utf-8", errors="ignore")
    if field.fmt is None:
        if field.size == 1:
            value = payload[0]
        else:
            value = int.from_bytes(payload, byteorder="little" if endian == "<" else "big")
        return None if value == INVALID_VALUES.get(field.type_name) else value
    count = field.size // struct.calcsize(field.fmt)
    fmt = endian + (field.fmt * count)
    values = struct.unpack(fmt, payload[: struct.calcsize(fmt)])
    cleaned = [None if v == INVALID_VALUES.get(field.type_name) else v for v in values]
    if len(cleaned) == 1:
        return cleaned[0]
    return cleaned


def parse_fit_messages(data: bytes) -> list[dict[str, Any]]:
    if len(data) < 14 or data[8:12] != b".FIT":
        return []
    header_size = data[0]
    data_size = struct.unpack_from("<I", data, 4)[0]
    offset = header_size
    end = min(len(data), header_size + data_size)
    local_defs: dict[int, LocalDef] = {}
    messages: list[dict[str, Any]] = []
    last_timestamp: int | None = None

    while offset < end:
        header = data[offset]
        offset += 1
        compressed = bool(header & 0x80)
        is_definition = bool(header & 0x40)
        has_developer_fields = bool(header & 0x20)

        if compressed:
            local_num = (header >> 5) & 0x03
            time_offset = header & 0x1F
            definition = local_defs.get(local_num)
            if definition is None:
                break
            if last_timestamp is not None:
                timestamp = (last_timestamp & ~0x1F) + time_offset
                if timestamp <= last_timestamp - 16:
                    timestamp += 0x20
            else:
                timestamp = None
        else:
            local_num = header & 0x0F
            timestamp = None

        if is_definition:
            if offset + 5 > end:
                break
            offset += 1  # reserved
            arch = data[offset]
            offset += 1
            endian = ">" if arch == 1 else "<"
            global_msg = struct.unpack_from(endian + "H", data, offset)[0]
            offset += 2
            field_count = data[offset]
            offset += 1
            fields: list[FieldDef] = []
            for _ in range(field_count):
                if offset + 3 > end:
                    break
                num, size, base_type = data[offset], data[offset + 1], data[offset + 2]
                offset += 3
                type_name, _, fmt = BASE_TYPES.get(base_type, ("unknown", size, None))
                name = FIELD_NAMES.get(global_msg, {}).get(num, f"field_{num}")
                fields.append(FieldDef(num, size, base_type, name, fmt, type_name))
            if has_developer_fields and offset < end:
                dev_field_count = data[offset]
                offset += 1 + dev_field_count * 3
            local_defs[local_num] = LocalDef(global_msg, endian, fields)
            continue

        definition = local_defs.get(local_num)
        if definition is None:
            break
        message: dict[str, Any] = {"global_msg": definition.global_msg}
        for field in definition.fields:
            payload = data[offset : offset + field.size]
            offset += field.size
            value = read_field(payload, field, definition.endian)
            value = scaled(definition.global_msg, field.name, value)
            message[field.name] = value
        if timestamp is not None:
            message["timestamp"] = fit_time(timestamp)
        if isinstance(message.get("timestamp"), datetime):
            last_timestamp = int((message["timestamp"] - FIT_EPOCH).total_seconds())
        messages.append(message)

    return messages


def safe_median(values: list[float]) -> float:
    values = [v for v in values if pd.notna(v)]
    return float(np.median(values)) if values else np.nan


def summarize_fit(filename: str, data: bytes) -> dict[str, Any] | None:
    messages = parse_fit_messages(data)
    if not messages:
        return None

    sessions = [m for m in messages if m["global_msg"] == 18]
    laps = [m for m in messages if m["global_msg"] == 19]
    records = [m for m in messages if m["global_msg"] == 20]
    session = sessions[-1] if sessions else {}

    sport = session.get("sport")
    sub_sport = session.get("sub_sport")
    start_time = session.get("start_time")
    if not isinstance(start_time, datetime):
        timestamps = [r.get("timestamp") for r in records if isinstance(r.get("timestamp"), datetime)]
        start_time = min(timestamps) if timestamps else None
    if not isinstance(start_time, datetime):
        return None

    record_rows = []
    for rec in records:
        timestamp = rec.get("timestamp")
        if not isinstance(timestamp, datetime):
            continue
        speed = rec.get("enhanced_speed")
        if speed is None:
            speed = rec.get("speed")
        record_rows.append(
            {
                "timestamp": timestamp,
                "speed_mps": speed,
                "heart_rate": rec.get("heart_rate"),
                "distance_m": rec.get("distance"),
            }
        )
    record_rows.sort(key=lambda r: r["timestamp"])

    speeds = [r["speed_mps"] for r in record_rows if r.get("speed_mps") is not None]
    moving_speeds = [s for s in speeds if s and s >= 1.5]
    hr_values = [r["heart_rate"] for r in record_rows if r.get("heart_rate") is not None]

    fast_threshold = 3.0  # 5:33/km or faster
    slow_threshold = 2.35  # 7:05/km or slower
    fast_segments = 0
    slow_segments = 0
    transitions = 0
    previous_zone: str | None = None
    fast_seconds = 0
    slow_seconds = 0
    for i, rec in enumerate(record_rows):
        speed = rec.get("speed_mps")
        if speed is None:
            zone = None
        elif speed >= fast_threshold:
            zone = "fast"
            fast_seconds += 1
        elif speed <= slow_threshold:
            zone = "slow"
            slow_seconds += 1
        else:
            zone = "middle"
        if zone in {"fast", "slow"} and zone != previous_zone:
            if zone == "fast":
                fast_segments += 1
            else:
                slow_segments += 1
            if previous_zone in {"fast", "slow"}:
                transitions += 1
        if zone in {"fast", "slow"}:
            previous_zone = zone

    lap_distances = [lap.get("total_distance") for lap in laps if lap.get("total_distance")]
    lap_timer_times = [lap.get("total_timer_time") for lap in laps if lap.get("total_timer_time")]
    lap_speeds = [lap.get("avg_speed") for lap in laps if lap.get("avg_speed")]
    short_lap_count = sum(1 for distance in lap_distances if 150 <= distance <= 1200)
    meaningful_laps = []
    for lap in laps:
        distance = lap.get("total_distance")
        timer_time = lap.get("total_timer_time")
        if not distance or not timer_time or distance < 100 or timer_time < 25:
            continue
        pace = (timer_time / 60) / (distance / 1000)
        meaningful_laps.append((distance, timer_time, pace))
    structured_short_laps = [
        lap
        for lap in meaningful_laps
        if 150 <= lap[0] <= 900 and not (930 <= lap[0] <= 1070)
    ]
    fast_structured_short_laps = [lap for lap in structured_short_laps if lap[2] <= 5.5]

    timer_time = session.get("total_timer_time")
    distance_m = session.get("total_distance")
    avg_speed = session.get("avg_speed")
    if not distance_m and record_rows:
        distances = [r["distance_m"] for r in record_rows if r.get("distance_m") is not None]
        distance_m = max(distances) if distances else None

    speed_cv = float(np.std(moving_speeds) / np.mean(moving_speeds)) if len(moving_speeds) >= 10 and np.mean(moving_speeds) else np.nan
    p90 = float(np.percentile(moving_speeds, 90)) if moving_speeds else np.nan
    p10 = float(np.percentile(moving_speeds, 10)) if moving_speeds else np.nan
    speed_range = p90 - p10 if pd.notna(p90) and pd.notna(p10) else np.nan
    lap_speed_cv = float(np.std(lap_speeds) / np.mean(lap_speeds)) if len(lap_speeds) >= 3 and np.mean(lap_speeds) else np.nan

    return {
        "fit_file": filename,
        "start_time_utc": start_time,
        "sport": SPORTS.get(sport, sport),
        "sub_sport": SUB_SPORTS.get(sub_sport, sub_sport),
        "distance_km_fit": distance_m / 1000 if distance_m else np.nan,
        "timer_min_fit": timer_time / 60 if timer_time else np.nan,
        "avg_speed_mps_fit": avg_speed,
        "elevation_gain_m_fit": session.get("total_ascent"),
        "max_hr_fit": session.get("max_heart_rate"),
        "record_count": len(record_rows),
        "lap_count_fit": len(laps),
        "short_lap_count_fit": short_lap_count,
        "meaningful_lap_count_fit": len(meaningful_laps),
        "structured_short_lap_count_fit": len(structured_short_laps),
        "fast_structured_short_lap_count_fit": len(fast_structured_short_laps),
        "structured_short_lap_distances_m_fit": "/".join(str(round(lap[0])) for lap in structured_short_laps),
        "structured_short_lap_paces_fit": "/".join(str(round(lap[2], 2)) for lap in structured_short_laps),
        "median_lap_distance_m_fit": safe_median(lap_distances),
        "median_lap_timer_s_fit": safe_median(lap_timer_times),
        "speed_cv_fit": speed_cv,
        "speed_p90_p10_mps_fit": speed_range,
        "lap_speed_cv_fit": lap_speed_cv,
        "fast_segments_fit": fast_segments,
        "slow_segments_fit": slow_segments,
        "fast_slow_transitions_fit": transitions,
        "fast_seconds_fit": fast_seconds,
        "slow_seconds_fit": slow_seconds,
        "hr_range_fit": (max(hr_values) - min(hr_values)) if hr_values else np.nan,
        "avg_hr_fit": float(np.mean(hr_values)) if hr_values else np.nan,
    }


def load_fit_summaries() -> pd.DataFrame:
    rows = []
    with zipfile.ZipFile(UPLOADED_ZIP) as zipf:
        for info in zipf.infolist():
            if not info.filename.lower().endswith(".fit"):
                continue
            if info.file_size < 500:
                continue
            summary = summarize_fit(info.filename, zipf.read(info))
            if summary is not None:
                rows.append(summary)
    fit = pd.DataFrame(rows)
    if fit.empty:
        return fit
    fit["start_time_utc"] = pd.to_datetime(fit["start_time_utc"], utc=True)
    return fit.sort_values("start_time_utc").reset_index(drop=True)


def match_runs_to_fit(runs: pd.DataFrame, fit: pd.DataFrame) -> pd.DataFrame:
    runs = runs.copy()
    runs["start_time_utc"] = pd.to_datetime(runs["start_time_gmt"], utc=True, errors="coerce")
    matches = []
    fit_running = fit[fit["sport"].isin(["running", "fitness_equipment"])].copy()

    for idx, run in runs.iterrows():
        candidates = fit_running.copy()
        candidates["time_diff_s"] = (candidates["start_time_utc"] - run["start_time_utc"]).abs().dt.total_seconds()
        candidates = candidates[candidates["time_diff_s"] <= 600].copy()
        if candidates.empty:
            matches.append({"run_row": idx, "fit_match_quality": "missing"})
            continue
        candidates["distance_diff_km"] = (candidates["distance_km_fit"] - run["distance_km"]).abs()
        candidates["match_score"] = candidates["time_diff_s"] + candidates["distance_diff_km"].fillna(99) * 120
        best = candidates.sort_values("match_score").iloc[0].to_dict()
        best["run_row"] = idx
        best["fit_match_quality"] = "matched"
        matches.append(best)

    match_df = pd.DataFrame(matches).set_index("run_row")
    return pd.concat([runs, match_df.drop(columns=["start_time_utc"], errors="ignore")], axis=1)


def classify_from_fit(row: pd.Series) -> tuple[str, str, bool]:
    if row.get("fit_match_quality") != "matched":
        return "continuous", "no matched FIT detail; default continuous", False

    short_laps = row.get("structured_short_lap_count_fit")
    fast_short_laps = row.get("fast_structured_short_lap_count_fit")
    distances = row.get("structured_short_lap_distances_m_fit")
    paces = row.get("structured_short_lap_paces_fit")

    if pd.notna(short_laps) and short_laps >= 4:
        return (
            "interval_like",
            f"FIT lap structure: {int(short_laps)} structured sub-km laps, {int(fast_short_laps)} at <= 5.50 min/km; distances={distances}; paces={paces}",
            True,
        )
    return "continuous", "no structured short-lap interval pattern in FIT", False


def main() -> None:
    runs = pd.read_csv(PROCESSED / "runs_clean.csv")
    personal_records = pd.read_csv(PROCESSED / "personal_records_clean.csv")
    runs["start_time_local"] = pd.to_datetime(runs["start_time_local"], errors="coerce")
    runs = runs.sort_values("start_time_local").reset_index(drop=True)

    fit = load_fit_summaries()
    fit.to_csv(PROCESSED / "fit_activity_summaries.csv", index=False)

    merged = match_runs_to_fit(runs, fit)
    classified = merged.apply(classify_from_fit, axis=1, result_type="expand")
    merged["run_type_fit"] = classified[0]
    merged["fit_classification_reason"] = classified[1]
    merged["is_interval_like_fit"] = classified[2]

    pr_type_to_flag = {
        "Best 5km Run": "pr_5k",
        "Best 10km Run": "pr_10k",
        "Farthest Run": "pr_longest_distance",
    }
    prs = personal_records[
        personal_records["personalRecordType"].isin(pr_type_to_flag)
        & personal_records["activityId"].ne(0)
    ].copy()
    prs["activityId"] = prs["activityId"].astype(int)
    pr_flags_by_activity = (
        prs.assign(pr_flag=prs["personalRecordType"].map(pr_type_to_flag))
        .groupby("activityId")["pr_flag"]
        .agg(lambda values: sorted(set(values)))
        .to_dict()
    )
    merged["activityId_int"] = merged["activityId"].astype(int)
    merged["pr_types"] = merged["activityId_int"].map(lambda activity_id: ";".join(pr_flags_by_activity.get(activity_id, [])))
    for flag in pr_type_to_flag.values():
        merged[flag] = merged["pr_types"].str.contains(flag, regex=False)
    merged["has_selected_pr"] = merged[list(pr_type_to_flag.values())].any(axis=1)
    merged["threshold_effort_flag"] = (
        (~merged["is_interval_like_fit"])
        & (
            (merged["avgHr"] >= 165)
            | (merged["hr_zone_4_plus_pct"] >= 0.80)
        )
    )
    merged["pr_or_threshold_flag"] = merged["has_selected_pr"] | merged["threshold_effort_flag"]

    review_cols = [
        "run_index",
        "activityId",
        "start_time_local",
        "name",
        "locationName",
        "run_type_fit",
        "fit_classification_reason",
        "is_interval_like_fit",
        "fit_match_quality",
        "fit_file",
        "distance_km",
        "distance_km_fit",
        "duration_min",
        "timer_min_fit",
        "pace_min_per_km",
        "avgHr",
        "avg_hr_fit",
        "maxHr",
        "hr_zone_4_plus_pct",
        "hr_range_fit",
        "speed_cv_fit",
        "speed_p90_p10_mps_fit",
        "fast_slow_transitions_fit",
        "fast_segments_fit",
        "slow_segments_fit",
        "lap_count_fit",
        "short_lap_count_fit",
        "meaningful_lap_count_fit",
        "structured_short_lap_count_fit",
        "fast_structured_short_lap_count_fit",
        "structured_short_lap_distances_m_fit",
        "structured_short_lap_paces_fit",
        "lap_speed_cv_fit",
        "is_treadmill",
        "pr_5k",
        "pr_10k",
        "pr_longest_distance",
        "pr_types",
        "has_selected_pr",
        "threshold_effort_flag",
        "pr_or_threshold_flag",
    ]
    review = merged[[c for c in review_cols if c in merged.columns]].copy()
    review.to_csv(PROCESSED / "runs_fit_classified_review.csv", index=False)

    print("FIT summaries:", len(fit))
    print("Matched runs:", int((merged["fit_match_quality"] == "matched").sum()), "of", len(merged))
    print("Run type counts:")
    print(merged["run_type_fit"].value_counts().to_string())
    print("\nInterval-like candidates:")
    candidates = review[review["run_type_fit"].eq("interval_like")]
    if candidates.empty:
        print("(none)")
    else:
        print(candidates[["start_time_local", "name", "distance_km", "pace_min_per_km", "fit_classification_reason"]].to_string(index=False))
    print("\nUncertain mixed candidates:")
    uncertain = review[review["run_type_fit"].eq("uncertain_mixed")]
    if uncertain.empty:
        print("(none)")
    else:
        print(uncertain[["start_time_local", "name", "distance_km", "pace_min_per_km", "fit_classification_reason"]].to_string(index=False))


if __name__ == "__main__":
    main()
