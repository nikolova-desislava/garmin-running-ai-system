"""Recorded run metrics and splits. No coaching or narrative generation."""
from bisect import bisect_left
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
import json
import math
from uuid import UUID
from zipfile import ZipFile, BadZipFile

import fitdecode
from garmin_training import garmin_sync
from garmin_training.db.models import ImportedActivity, RunDetail
from garmin_training.training_overview import RUNNING

VERSION = 1


def value(x, *, signed=False):
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x):
        return None
    return float(x) if signed or x >= 0 else None


def stamp(x):
    if not isinstance(x, datetime):
        return None
    return (x.replace(tzinfo=timezone.utc) if x.tzinfo is None else x).timestamp()


def prefer(row, *keys):
    return next((row[k] for k in keys if row.get(k) is not None), None)


def kilometre_splits(points, start_time, total_distance):
    """Interpolate elapsed-time boundaries only with a complete, ordered distance stream."""
    if len(points) < 2 or total_distance is None or total_distance <= 0:
        return [], 'Distance samples are insufficient for calculated kilometre splits.'
    if any(p['distance_m'] is None for p in points):
        return [], 'Some distance samples are missing; calculated splits are unavailable.'
    if points[0]['distance_m'] > 50 or points[0]['elapsed_s'] > 30:
        return [], 'The recording starts too late for reliable kilometre splits.'
    samples = list(points)
    if samples[0]['elapsed_s'] > 0 or samples[0]['distance_m'] > 0:
        samples.insert(0, dict(elapsed_s=0., distance_m=0., hr=None))
    for a, b in zip(samples, samples[1:]):
        if b['elapsed_s'] <= a['elapsed_s'] or b['distance_m'] < a['distance_m'] or b['elapsed_s']-a['elapsed_s'] > 60:
            return [], 'Distance resets or recording gaps prevent reliable kilometre splits. Use recorded laps.'
    # Never extrapolate beyond the observed recording.
    distance = min(total_distance, samples[-1]['distance_m'])
    if distance <= 0:
        return [], 'No positive recorded distance is available.'
    boundaries = [0.] + [float(n) for n in range(1000, int(distance)+1, 1000)]
    if distance > boundaries[-1] + 1:
        boundaries.append(distance)
    distances = [p['distance_m'] for p in samples]
    def crossing(d):
        if d == 0:
            return 0.
        i = bisect_left(distances, d)
        if distances[i] == d:
            return samples[i]['elapsed_s']
        a, b = samples[i-1], samples[i]
        return a['elapsed_s'] + (d-a['distance_m'])/(b['distance_m']-a['distance_m'])*(b['elapsed_s']-a['elapsed_s'])
    rows = []
    for i, (d0, d1) in enumerate(zip(boundaries, boundaries[1:]), 1):
        t0, t1 = crossing(d0), crossing(d1)
        covered, integral = 0., 0.
        for a, b in zip(samples, samples[1:]):
            lo, hi = max(t0,a['elapsed_s']), min(t1,b['elapsed_s'])
            if hi <= lo or a.get('hr') is None or b.get('hr') is None:
                continue
            dt = b['elapsed_s']-a['elapsed_s']
            h0=a['hr']+(b['hr']-a['hr'])*(lo-a['elapsed_s'])/dt
            h1=a['hr']+(b['hr']-a['hr'])*(hi-a['elapsed_s'])/dt
            integral += (h0+h1)/2*(hi-lo)
            covered += hi-lo
        rows.append(dict(index=i, distance_m=d1-d0, elapsed_s=t1-t0, timer_s=None,
                         avg_hr=integral/covered if covered and covered >= .9*(t1-t0) else None,
                         max_hr=None, ascent_m=None, partial=d1-d0 < 999,
                         hr_coverage=covered/(t1-t0) if t1>t0 else 0))
    note = 'Calculated from distance and elapsed time, including pauses; boundary times are interpolated.'
    if total_distance-distance > 1:
        note += ' The unsampled finish is excluded.'
    return rows, note


def decode_fit(raw):
    records, laps, sessions = [], [], []
    try:
        with fitdecode.FitReader(BytesIO(raw), check_crc=fitdecode.CrcCheck.RAISE,
                                error_handling=fitdecode.ErrorHandling.RAISE) as reader:
            for frame in reader:
                if frame.frame_type != fitdecode.FIT_FRAME_DATA:
                    continue
                if frame.name in {'record','lap','session'}:
                    row = {f.name:f.value for f in frame.fields if f.value is not None}
                    {'record':records,'lap':laps,'session':sessions}[frame.name].append(row)
                    if len(records)>100000 or len(laps)>5000:
                        raise ValueError('This recording is too large for the run detail viewer.')
    except (fitdecode.FitError, KeyError, TypeError):
        raise ValueError('The original run file could not be decoded. Try downloading it again.') from None
    if len(sessions)!=1 or sessions[0].get('sport') != 'running':
        raise ValueError('This viewer supports a single running session. Multisport files are not supported yet.')
    session=sessions[0]
    start=stamp(session.get('start_time'))
    if start is None:
        raise ValueError('The recording has no run start time.')
    points=[]
    for r in records:
        timestamp=stamp(r.get('timestamp'))
        if timestamp is None or timestamp<start:
            continue
        speed=value(prefer(r,'enhanced_speed','speed'))
        cadence=value(r.get('cadence'))
        fraction=value(r.get('fractional_cadence')) or 0
        points.append(dict(elapsed_s=timestamp-start, distance_m=value(r.get('distance')),
            pace_s_km=1000/speed if speed and speed>0 else None, hr=value(r.get('heart_rate')),
            elevation_m=value(prefer(r,'enhanced_altitude','altitude'),signed=True),
            cadence_spm=2*(cadence+fraction) if cadence is not None else None))
    if any(b['elapsed_s']<=a['elapsed_s'] for a,b in zip(points,points[1:])):
        raise ValueError('Run timestamps are not strictly ordered; this recording cannot be charted safely.')
    summary=dict(distance_m=value(session.get('total_distance')), timer_s=value(session.get('total_timer_time')),
        elapsed_s=value(session.get('total_elapsed_time')), avg_hr=value(session.get('avg_heart_rate')),
        max_hr=value(session.get('max_heart_rate')), ascent_m=value(session.get('total_ascent')),
        descent_m=value(session.get('total_descent')))
    recorded=[]
    for i,r in enumerate(laps,1):
        recorded.append(dict(index=i,distance_m=value(r.get('total_distance')),
            elapsed_s=value(r.get('total_elapsed_time')),timer_s=value(r.get('total_timer_time')),
            avg_hr=value(r.get('avg_heart_rate')),max_hr=value(r.get('max_heart_rate')),
            ascent_m=value(r.get('total_ascent')),partial=False))
    splits,note=kilometre_splits(points,start,summary['distance_m'])
    return dict(version=VERSION,summary=summary,points=points,laps=recorded,kilometres=splits,
                split_note=note,point_count=len(points))


def download_details(identity):
    garmin_id=identity.removeprefix('garmin:')
    if not identity.startswith('garmin:') or not garmin_id.isascii() or not garmin_id.isdecimal():
        raise ValueError('This recording has no Garmin activity ID. Sync its Garmin activity before opening details.')
    key=garmin_sync.api_key()
    if not key:
        raise ValueError('Your Garmin Personal API key is missing.')
    token=garmin_sync.request('/personalapitoken-service/personal-api/personal-api-key/token',f'ApiKey {key}',method='POST').decode().strip()
    if len(token.split('.'))!=3:
        raise ValueError('Garmin returned an invalid access token.')
    raw=garmin_sync.request(f'/download-service/files/activity/{garmin_id}',f'Bearer {token}',
        accept='application/zip, application/x-zip-compressed, application/octet-stream')
    try:
        with ZipFile(BytesIO(raw)) as archive:
            files=[i for i in archive.infolist() if not i.is_dir() and i.filename.lower().endswith('.fit')]
            if len(files)!=1 or files[0].file_size>32*1024*1024 or files[0].flag_bits & 1:
                raise ValueError('Expected one original FIT file under 32 MB.')
            return decode_fit(archive.read(files[0]))
    except (BadZipFile, RuntimeError, NotImplementedError):
        raise ValueError('Garmin did not return a readable original activity ZIP.') from None


def detail(factory, activity_id, *, force=False, demo=False):
    identity=UUID(activity_id)
    with factory() as session:
        activity=session.get(ImportedActivity,identity)
        if activity is None:
            raise ValueError('This activity is no longer in your saved history.')
        if activity.sport not in RUNNING:
            raise ValueError('Select a running activity to open run details.')
        content=dict(activity.content)
        fingerprint=sha256(json.dumps(content,sort_keys=True).encode()).hexdigest()
        cached=session.get(RunDetail,identity)
        if not force and cached and cached.fingerprint==fingerprint and cached.content.get('version')==VERSION:
            return dict(activity=content,**cached.content,fetched_at=cached.fetched_at.isoformat(),cached=True)
    if demo:
        raise ValueError('This demo run has no detailed recording. Garmin downloads are disabled in demo mode.')
    result=download_details(content['identity'])
    now=datetime.now(timezone.utc)
    with factory.begin() as session:
        current=session.get(ImportedActivity,identity)
        if current is None or current.content!=content:
            raise ValueError('The activity changed while downloading. Please open it again.')
        cached=session.get(RunDetail,identity)
        if cached:
            cached.content=result;cached.fingerprint=fingerprint;cached.fetched_at=now
        else:
            session.add(RunDetail(activity_id=identity,fingerprint=fingerprint,content=result,fetched_at=now))
    return dict(activity=content,**result,fetched_at=now.isoformat(),cached=False)
