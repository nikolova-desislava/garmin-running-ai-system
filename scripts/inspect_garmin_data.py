"""Inventory Garmin response fields locally without saving raw records or credentials."""
from __future__ import annotations

import io
import json
import os
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, build_opener
from zipfile import ZipFile
from zoneinfo import ZoneInfo

import fitdecode
from dotenv import load_dotenv

from check_garmin_connection import BASE, NoRedirect


def fields(value):
    result = defaultdict(Counter)

    def walk(item, path):
        if isinstance(item, dict):
            for key, child in item.items():
                walk(child, f"{path}.{key}" if path else key)
        elif isinstance(item, list):
            result[path]["arrays"] += 1
            result[path]["elements"] += len(item)
            for child in item:
                walk(child, path + "[]")
        else:
            result[path]["observations"] += 1
            result[path]["null" if item is None else "empty" if item == "" else "populated"] += 1
            if isinstance(item, (int, float)) and not isinstance(item, bool):
                result[path]["zero"] += int(item == 0)
                result[path]["negative"] += int(item < 0)
    walk(value, "")
    return dict(result)


def main():
    root = Path(__file__).resolve().parents[1]
    load_dotenv(root / ".env")
    key = os.environ.get("GARMIN_PERSONAL_API_KEY", "").strip()
    if not key:
        print("Missing Garmin key")
        return 1
    opener = build_opener(NoRedirect())

    def request(path, params=None, binary=False, auth=None):
        url = BASE + path + ("?" + urlencode(params) if params else "")
        req = Request(url, method="POST" if auth else "GET", headers={
            "Authorization": auth or f"Bearer {token}",
            "Accept": "application/zip, application/x-zip-compressed, application/octet-stream" if binary else "*/*",
        })
        with opener.open(req, timeout=30) as response:
            raw = response.read(32 * 1024 * 1024 + 1)
        if len(raw) > 32 * 1024 * 1024:
            raise ValueError("Size limit")
        return raw if binary or auth else json.loads(raw) if raw else None

    inventory = {}

    def probe(label, path, params=None):
        try:
            data = request(path, params)
            inventory[label] = {"status": "ok", "fields": fields(data)}
            print(f"OK {label}", flush=True)
            return data
        except HTTPError as exc:
            inventory[label] = {"status": f"HTTP {exc.code}"}
        except (URLError, TimeoutError, OSError, ValueError):
            inventory[label] = {"status": "connection or response error"}
        print(f"UNAVAILABLE {label}: {inventory[label]['status']}", flush=True)
        return None

    try:
        token = request("/personalapitoken-service/personal-api/personal-api-key/token", auth=f"ApiKey {key}").decode().strip()
    except (URLError, TimeoutError, OSError, ValueError):
        print("Authentication failed (credentials and response omitted)")
        return 1
    today = datetime.now(ZoneInfo("Europe/Sofia")).date()
    end = (today - timedelta(days=1)).isoformat()
    start = (today - timedelta(days=28)).isoformat()
    dates = {"startDate": start, "endDate": end}
    recent = probe("activities_latest_100", "/activitylist-service/activities/search/activities", {"start": 0, "limit": 100})
    if isinstance(recent, list):
        inventory["activities_latest_100"]["types"] = dict(Counter(a.get("activityType", {}).get("typeKey", "unknown") for a in recent))
        stamps = [a.get("startTimeLocal") for a in recent if a.get("startTimeLocal")]
        inventory["activities_latest_100"]["sample_date_range"] = [min(stamps), max(stamps)] if stamps else []
        selected = {}
        for activity in recent:
            kind = activity.get("activityType", {}).get("typeKey", "unknown")
            if kind not in selected:
                selected[kind] = activity
        for kind, activity in list(selected.items())[:5]:
            activity_id = str(activity.get("activityId", ""))
            if not activity_id.isascii() or not activity_id.isdecimal():
                continue
            probe(f"activity_detail_{kind}", f"/activity-service/activity/{activity_id}")
            try:
                raw = request(f"/download-service/files/activity/{activity_id}", binary=True)
                messages = defaultdict(lambda: {"messages": 0, "fields": defaultdict(Counter)})
                with ZipFile(io.BytesIO(raw)) as archive:
                    for member in archive.infolist():
                        if not member.filename.lower().endswith(".fit") or member.file_size > 32 * 1024 * 1024:
                            continue
                        with fitdecode.FitReader(io.BytesIO(archive.read(member))) as reader:
                            for frame in reader:
                                if frame.frame_type != fitdecode.FIT_FRAME_DATA:
                                    continue
                                msg = messages[frame.name]
                                msg["messages"] += 1
                                for field in frame.fields:
                                    stats = msg["fields"][field.name]
                                    stats["null" if field.value is None else "populated"] += 1
                                    if field.units:
                                        stats["unit:" + str(field.units)] += 1
                inventory[f"fit_{kind}"] = {"status": "ok", "messages": messages}
                print(f"OK FIT {kind}", flush=True)
            except (URLError, OSError, ValueError, fitdecode.FitError):
                inventory[f"fit_{kind}"] = {"status": "download/decode failed"}
    for years in (1, 3, 5):
        cutoff = (today - timedelta(days=365 * years)).isoformat()
        data = probe(f"activities_before_{cutoff}", "/activitylist-service/activities/search/activities", {"start": 0, "limit": 1, "endDate": cutoff})
        if isinstance(data, list):
            inventory[f"activities_before_{cutoff}"]["records"] = len(data)
            inventory[f"activities_before_{cutoff}"]["returned_dates"] = [a.get("startTimeLocal") for a in data]
    probes = [
        ("daily_summaries_28d", "/usersummary-service/v2/dailysummaries", dates),
        ("sleep_28d", "/sleep-service/sleep/dailySleepSummariesByDate", dates),
        ("sleep_detail", "/sleep-service/sleep/dailySleep", {"date": end}),
        ("hrv_28d", f"/hrv-service/hrv/daily/{start}/{end}", None),
        ("hrv_detail", f"/hrv-service/hrv/{end}", None),
        ("body_battery_28d", "/wellness-service/wellness/bodyBattery/reports/daily", dates),
        ("heart_rate_detail", "/wellness-service/wellness/dailyHeartRate", {"date": end}),
        ("steps_28d", f"/usersummary-service/stats/steps/daily/{start}/{end}", None),
        ("stress_28d", f"/usersummary-service/stats/stress/daily/{start}/{end}", None),
        ("hydration_28d", f"/usersummary-service/stats/hydration/daily/{start}/{end}", None),
        ("weight_28d", f"/weight-service/weight/range/{start}/{end}", {"includeAll": "true"}),
        ("heart_rate_zones", "/biometric-service/heartRateZones/v2", None),
        ("fitness_age", f"/fitnessage-service/fitnessage/v2/{end}", None),
        ("spo2", f"/wellness-service/wellness/daily/spo2acclimation/{end}", None),
        ("food_logs", f"/nutrition-service/food/logs/{end}", None),
        ("menstrual_summary", f"/periodichealth-service/menstrualcycle/summary/{end}", None),
    ]
    for label, path, params in probes:
        probe(label, path, params)
    for years in (1, 3):
        old = (today - timedelta(days=365 * years)).isoformat()
        probe(f"daily_summary_{old}", "/usersummary-service/v2/dailysummaries", {"startDate": old, "endDate": old})
        probe(f"sleep_{old}", "/sleep-service/sleep/dailySleep", {"date": old})
    output = root / "artifacts" / "garmin-data-inventory.json"
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps({"window": dates, "inventory": inventory}, indent=2) + "\n")
    print(f"Field inventory saved locally: {output}")
    print("No raw responses, credentials, names, coordinates or activity IDs saved. Database untouched.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
