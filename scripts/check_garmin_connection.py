"""Read-only Garmin Personal API smoke check; never prints or saves credentials/data.

Run with .venv/bin/python scripts/check_garmin_connection.py.
Endpoint reference: https://github.com/garmin/connect-personal-api-python
"""

from __future__ import annotations

import argparse
import io
import json
import os
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zipfile import BadZipFile, ZipFile
from zoneinfo import ZoneInfo

from dotenv import load_dotenv


BASE = "https://personal.connectapi.garmin.com"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", type=date.fromisoformat, help="Wellness day (default: yesterday in Sofia)")
    parser.add_argument("--before", type=date.fromisoformat, help="Historical activity cutoff (default: one year ago)")
    args = parser.parse_args()
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    key = os.environ.get("GARMIN_PERSONAL_API_KEY", "").strip()
    if not key:
        print("Missing GARMIN_PERSONAL_API_KEY in the environment or local .env.")
        return 1
    today = datetime.now(ZoneInfo("Europe/Sofia")).date()
    day = (args.date or today - timedelta(days=1)).isoformat()
    cutoff = (args.before or today - timedelta(days=365)).isoformat()
    opener = build_opener(NoRedirect())
    failures = []

    def request(path, authorization, *, params=None, method="GET", binary=False):
        url = BASE + path
        if params:
            url += "?" + urlencode(params)
        req = Request(url, method=method, headers={
            "Authorization": authorization,
            "Accept": "application/zip, application/x-zip-compressed, application/octet-stream" if binary else "*/*",
        })
        with opener.open(req, timeout=30) as response:
            raw = response.read(32 * 1024 * 1024 + 1)
        if len(raw) > 32 * 1024 * 1024:
            raise ValueError("Response exceeds smoke-check size limit")
        return raw

    def check(label, operation):
        try:
            value = operation()
            if isinstance(value, list):
                shape = f"{len(value)} returned records"
            elif isinstance(value, dict):
                shape = f"JSON object with {len(value)} top-level fields"
            else:
                shape = "empty response" if value is None else "response received"
            print(f"PASS {label}: {shape}")
            return value
        except HTTPError as exc:
            print(f"FAIL {label}: HTTP {exc.code}")
        except URLError:
            print(f"FAIL {label}: network connection failed")
        except (ValueError, KeyError, TypeError, BadZipFile, TimeoutError, OSError):
            print(f"FAIL {label}: unexpected response or connection error")
        failures.append(label)
        return None

    def authenticate():
        raw = request(
            "/personalapitoken-service/personal-api/personal-api-key/token",
            f"ApiKey {key}", method="POST",
        )
        token = raw.decode().strip()
        if len(token.split(".")) != 3:
            raise ValueError("Expected bearer token")
        return token

    token = check("Authentication", authenticate)
    if not token:
        return 1

    def get(path, params=None):
        raw = request(path, f"Bearer {token}", params=params)
        return json.loads(raw) if raw else None

    recent = check("Recent activities", lambda: get(
        "/activitylist-service/activities/search/activities", {"start": 0, "limit": 3},
    ))
    check(f"Activities before {cutoff}", lambda: get(
        "/activitylist-service/activities/search/activities",
        {"start": 0, "limit": 1, "endDate": cutoff},
    ))
    if isinstance(recent, list) and recent:
        def original():
            activity_id = str(recent[0]["activityId"])
            if not activity_id.isascii() or not activity_id.isdecimal():
                raise ValueError("Invalid activity ID")
            raw = request(f"/download-service/files/activity/{activity_id}", f"Bearer {token}", binary=True)
            with ZipFile(io.BytesIO(raw)) as archive:
                return {"archive_members": len(archive.infolist())}
        check("Original activity ZIP (in memory only)", original)
    else:
        print("SKIP Original activity file: no recent activity returned")
    check(f"Sleep {day}", lambda: get("/sleep-service/sleep/dailySleep", {"date": day}))
    check(f"HRV {day}", lambda: get(f"/hrv-service/hrv/{day}"))
    check(f"Body Battery {day}", lambda: get(
        "/wellness-service/wellness/bodyBattery/reports/daily",
        {"startDate": day, "endDate": day},
    ))
    print("Finished. No database changes; no API responses or tokens saved.")
    print("PASS means request succeeded; wellness objects may still contain missing measurements.")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
