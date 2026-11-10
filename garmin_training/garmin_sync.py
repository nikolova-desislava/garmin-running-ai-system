"""Garmin Personal API activity summaries for the local single-user report."""
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from dotenv import dotenv_values
from sqlalchemy import select
from garmin_training.activity_import import activity, numeric
from garmin_training.db.models import ActivityImport, ImportedActivity

BASE = 'https://personal.connectapi.garmin.com'
SYNC_NAME = 'Garmin API sync'


def api_key():
    return (os.environ.get('GARMIN_PERSONAL_API_KEY') or dotenv_values(
        Path(__file__).resolve().parents[1] / '.env').get('GARMIN_PERSONAL_API_KEY') or '').strip()


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request(path, authorization, *, params=None, method='GET', accept='*/*'):
    req = Request(BASE + path + ('?' + urlencode(params) if params else ''), method=method,
                  headers={'Authorization': authorization, 'Accept': accept})
    try:
        with build_opener(NoRedirect()).open(req, timeout=30) as response:
            body = response.read(16 * 1024 * 1024 + 1)
        if len(body) > 16 * 1024 * 1024:
            raise ValueError('Garmin returned too much data. Try a shorter period.')
        return body
    except HTTPError as exc:
        messages = {401: 'Garmin rejected the key or token. Check that your Personal API key is active.',
                    403: 'Garmin denied access. Check your Personal API key permissions.',
                    429: 'Garmin is limiting requests. Wait a few minutes, then retry.'}
        raise ValueError(messages.get(exc.code, f'Garmin request failed (HTTP {exc.code}). Try again later.')) from None
    except (URLError, TimeoutError, OSError):
        raise ValueError('Could not reach Garmin. Check your connection and try again.') from None


def normalize(row):
    identity = str(row.get('activityId', ''))
    if not identity.isascii() or not identity.isdecimal():
        raise ValueError('Garmin returned an activity without a valid ID.')
    def timestamp(value, utc=False):
        if not value:
            return None
        d = datetime.fromisoformat(value.replace('Z', '+00:00'))
        return (d.replace(tzinfo=timezone.utc) if d.tzinfo is None else d.astimezone(timezone.utc)) if utc else d
    # Personal API summaries use metres/seconds, unlike account-export summaries.
    return activity(f'garmin:{identity}', row.get('activityName'),
        (row.get('activityType') or {}).get('typeKey', 'other'),
        timestamp(row.get('startTimeGMT'), True), timestamp(row.get('startTimeLocal')),
        'Garmin API', distance_m=numeric(row.get('distance')), timer_s=numeric(row.get('duration')),
        elapsed_s=numeric(row.get('elapsedDuration')), moving_s=numeric(row.get('movingDuration')),
        avg_hr=numeric(row.get('averageHR')), max_hr=numeric(row.get('maxHR')))


def fetch_activities(start, end):
    key = api_key()
    if not key:
        raise ValueError('Add GARMIN_PERSONAL_API_KEY to your local .env to connect Garmin.')
    token = request('/personalapitoken-service/personal-api/personal-api-key/token',
                    f'ApiKey {key}', method='POST').decode().strip()
    if len(token.split('.')) != 3:
        raise ValueError('Garmin returned an invalid access token.')
    rows = {}
    for offset in range(0, 10000, 100):
        try:
            page = json.loads(request('/activitylist-service/activities/search/activities',
                f'Bearer {token}', params={'start': offset, 'limit': 100,
                'startDate': start.isoformat(), 'endDate': end.isoformat()}))
            if not isinstance(page, list):
                raise TypeError()
            normalized = [normalize(r) for r in page]
        except (TypeError, KeyError, json.JSONDecodeError, AttributeError, OverflowError):
            raise ValueError('Garmin returned an unexpected activity response. No data was saved.') from None
        before = len(rows)
        for row in normalized:
            rows[row['identity']] = row
        if len(page) < 100:
            return [r for r in rows.values() if start.isoformat() <= r['activity_date'] <= end.isoformat()]
        if len(rows) == before:
            raise ValueError('Garmin repeated a page of activities. No data was saved; try again later.')
    raise ValueError('This period exceeds the sync limit. Choose a shorter period.')


def sync_range(start, end):
    if start > end or (end-start).days > 366*5:
        raise ValueError('Choose a valid period of five years or less.')
    return start - timedelta(days=(end-start).days+1), end


def sync_status(session, start, end, *, enabled=True):
    start, end = sync_range(start, end)
    records = session.scalars(select(ActivityImport).where(ActivityImport.filename == SYNC_NAME)
                              .order_by(ActivityImport.created_at.desc(), ActivityImport.id.desc()))
    latest = None
    for record in records:
        result = record.result
        if result.get('start', '9999') <= str(start) and result.get('end', '') >= str(end):
            if latest is None or result['synced_at'] > latest['synced_at']:
                latest = result
    configured = enabled and bool(api_key())
    fresh = latest and (datetime.now(timezone.utc)-datetime.fromisoformat(latest['synced_at'])).total_seconds() < 900
    return dict(configured=configured, needs_sync=configured and not bool(fresh), last_sync=latest)


def save_activities(session, rows, start, end):
    existing = list(session.scalars(select(ImportedActivity)))
    by_id = {r.identity: r for r in existing}
    starts = {r.content.get('start_utc') for r in existing if r.content.get('start_utc')}
    result = dict(added=0, updated=0, existing=0, overlaps=0, failed=0, warnings=[],
                  source_note='Garmin Personal API activity summaries', start=str(start), end=str(end),
                  synced_at=datetime.now(timezone.utc).isoformat())
    batch = ActivityImport(filename=SYNC_NAME, file_hash=sha256(json.dumps(rows,sort_keys=True).encode()).hexdigest(), result={})
    session.add(batch)
    session.flush()
    for row in rows:
        old = by_id.get(row['identity'])
        if old:
            if old.content == row:
                result['existing'] += 1
            else:
                old.content = row
                old.activity_date = date.fromisoformat(row['activity_date'])
                old.sport = row['sport']
                old.import_id = batch.id
                result['updated'] += 1
        elif row.get('start_utc') and row['start_utc'] in starts:
            result['overlaps'] += 1
        else:
            saved = ImportedActivity(identity=row['identity'], import_id=batch.id,
                activity_date=date.fromisoformat(row['activity_date']), sport=row['sport'], content=row)
            session.add(saved)
            by_id[row['identity']] = saved
            starts.add(row.get('start_utc'))
            result['added'] += 1
    batch.result = result
    return result


def sync(factory, start, end, *, force=False):
    with factory() as session:
        status = sync_status(session, start, end)
        if not force and status['last_sync'] and not status['needs_sync'] and status['configured']:
            return {**status['last_sync'], 'cached': True}
    fetch_start, fetch_end = sync_range(start, end)
    rows = fetch_activities(fetch_start, fetch_end)
    with factory.begin() as session:
        return save_activities(session, rows, fetch_start, fetch_end)
