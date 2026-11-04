"""Local Garmin activity imports. No planning writes or model calls."""
from datetime import date, datetime, timezone
from hashlib import sha256
from io import BytesIO
import json
import math
from pathlib import Path
import re
import tempfile
import zipfile

import fitdecode
from sqlalchemy import select

from garmin_training.db.models import ActivityImport, ImportedActivity

MAX_UPLOAD = 2 * 1024**3
MAX_MEMBER = 128 * 1024**2
MAX_EXPANDED = 4 * 1024**3
MAX_ACTIVITIES = 100_000


def numeric(value, divisor=1):
    if value is None or isinstance(value, bool):
        return None
    value = float(value) / divisor
    return value if math.isfinite(value) and value >= 0 else None


def epoch_ms(value):
    if value is None:
        return None
    return datetime.fromtimestamp(float(value) / 1000, timezone.utc)


def activity(identity, name, sport, start, local, source, **metrics):
    if start is None and local is None:
        raise ValueError("Activity has no usable start date")
    sport = str(sport)
    return dict(identity=identity, name=str(name or sport.replace('_', ' ').title())[:255],
                sport=str(sport)[:100], start_utc=start.isoformat() if start else None,
                activity_date=(local or start).date().isoformat(),
                date_basis="recorded local time" if local else "UTC (local time unavailable)",
                source=source, **metrics)


def summary_activity(row):
    identity = row.get("activityId")
    if identity is None:
        raise ValueError("Garmin activity ID is missing")
    sport = row.get("activityType") or "other"
    if isinstance(sport, dict):
        sport = sport.get("typeKey", "other")
    # DI-Connect summary units differ from FIT: centimetres and milliseconds.
    return activity(f"garmin:{identity}", row.get("name"), sport,
                    epoch_ms(row.get("startTimeGmt")), epoch_ms(row.get("startTimeLocal")),
                    "Garmin export", distance_m=numeric(row.get("distance"), 100),
                    elapsed_s=numeric(row.get("elapsedDuration"), 1000),
                    timer_s=numeric(row.get("duration"), 1000),
                    moving_s=numeric(row.get("movingDuration"), 1000),
                    avg_hr=numeric(row.get("avgHr")), max_hr=numeric(row.get("maxHr")))


def fit_activities(data, filename):
    sessions, file_id, local_offset = [], {}, None
    with fitdecode.FitReader(BytesIO(data), check_crc=fitdecode.CrcCheck.RAISE,
                             error_handling=fitdecode.ErrorHandling.RAISE) as reader:
        for frame in reader:
            if frame.frame_type != fitdecode.FIT_FRAME_DATA:
                continue
            if frame.name in {"session", "file_id", "activity"}:
                fields = {f.name: f.value for f in frame.fields}
                if frame.name == "session":
                    sessions.append(fields)
                elif frame.name == "file_id":
                    file_id = fields
                elif isinstance(fields.get("local_timestamp"), datetime) and isinstance(fields.get("timestamp"), datetime):
                    local_offset = fields["local_timestamp"].replace(tzinfo=None) - fields["timestamp"].replace(tzinfo=None)
    if not sessions:
        raise ValueError("No recorded activity sessions found in FIT file")
    digest = sha256(data).hexdigest()
    # Garmin's original-activity downloads often include the stable Connect ID.
    match = re.fullmatch(r"(\d+)(?:_ACTIVITY)?\.fit", Path(filename).name, re.I)
    result = []
    for i, session in enumerate(sessions):
        start = session.get("start_time")
        if isinstance(start, datetime):
            start = start.replace(tzinfo=timezone.utc) if start.tzinfo is None else start.astimezone(timezone.utc)
        else:
            start = None
        recorded_id = [file_id.get(k) for k in ("manufacturer", "product", "serial_number", "time_created")]
        if all(v is not None for v in recorded_id) and start:
            recording_key = sha256(json.dumps([*map(str, recorded_id), start.isoformat(), i]).encode()).hexdigest()
        else:
            recording_key = digest + f":{i}"
        identity = f"garmin:{match[1]}" if match and len(sessions) == 1 else f"fit:{recording_key}"
        sport = session.get("sport") or "other"
        sub = session.get("sub_sport")
        if sub in {"treadmill", "indoor_running"}:
            sport = "treadmill_running"
        elif sub in {"strength_training", "hiit"}:
            sport = sub
        result.append(activity(identity, None, sport, start,
                               start + local_offset if start and local_offset is not None else None,
                               "FIT file", distance_m=numeric(session.get("total_distance")),
                               elapsed_s=numeric(session.get("total_elapsed_time")),
                               timer_s=numeric(session.get("total_timer_time")), moving_s=None,
                               avg_hr=numeric(session.get("avg_heart_rate")), max_hr=numeric(session.get("max_heart_rate"))))
    return result


def archive_members(file, kind, budget, depth=0):
    """Read members in place; never extract paths supplied by the archive."""
    if depth > 3:
        raise ValueError("Too many nested ZIP levels")
    with zipfile.ZipFile(file) as archive:
        entries = archive.infolist()
        budget[1] += len(entries)
        if budget[1] > 100_000:
            raise ValueError("Archive contains too many files")
        for info in entries:
            name = info.filename.lower()
            selected = (name.endswith('_summarizedactivities.json') if kind == 'summary' else name.endswith('.fit'))
            if info.is_dir() or not (selected or name.endswith('.zip')):
                continue
            # During the summary pass, UploadedFiles archives only contain originals.
            if kind == 'summary' and name.endswith('.zip') and 'uploadedfiles' in name:
                continue
            budget[0] += info.file_size
            if budget[0] > MAX_EXPANDED or info.file_size > (MAX_UPLOAD if name.endswith('.zip') else MAX_MEMBER):
                raise ValueError("Archive is too large when expanded; upload smaller parts")
            if info.flag_bits & 1:
                raise ValueError("Password-protected archives are not supported")
            if name.endswith('.zip'):
                with tempfile.TemporaryFile() as nested, archive.open(info) as source:
                    while chunk := source.read(1024 * 1024):
                        nested.write(chunk)
                    nested.seek(0)
                    yield from archive_members(nested, kind, budget, depth + 1)
            else:
                yield info.filename, archive.read(info)


def parse_upload(file, filename):
    """Build a preview; malformed individual records are reported and skipped."""
    filename = Path(filename.replace('\\', '/')).name[:255]
    suffix = Path(filename).suffix.lower()
    if suffix not in {'.zip', '.fit'}:
        raise ValueError("Choose a Garmin ZIP export or a FIT activity file")
    file.seek(0)
    digest = sha256()
    size = 0
    while chunk := file.read(1024 * 1024):
        size += len(chunk)
        digest.update(chunk)
    if not 0 < size <= MAX_UPLOAD:
        raise ValueError("Choose a non-empty file up to 2 GB")
    file.seek(0)
    rows, warnings, failed = [], [], 0
    def warning(name, message):
        nonlocal failed
        failed += 1
        if len(warnings) < 30:
            warnings.append(f"{Path(name).name}: {message}")
    if suffix == '.fit':
        if size > MAX_MEMBER:
            raise ValueError("Individual FIT files must be under 128 MB")
        try:
            rows = fit_activities(file.read(), filename)
        except (fitdecode.FitError, KeyError, TypeError):
            raise ValueError("Could not read a complete FIT activity. Check that the original file is intact.") from None
        source_note = 'Recorded FIT session summaries.'
    else:
        # Prefer Connect summaries for a full export to avoid counting its FIT
        # originals a second time. FIT-only ZIPs use the same parser as single files.
        summary_files = 0
        try:
            for name, data in archive_members(file, 'summary', [0, 0]):
                summary_files += 1
                try:
                    wrappers = json.loads(data)
                    if not isinstance(wrappers, list):
                        raise ValueError("Expected Garmin summary list")
                    for wrapper in wrappers:
                        for row in wrapper.get('summarizedActivitiesExport', []):
                            try:
                                rows.append(summary_activity(row))
                            except (ValueError, TypeError, OverflowError, OSError, AttributeError):
                                warning(name, "Activity has invalid fields or no usable date/identity")
                            if len(rows) > MAX_ACTIVITIES:
                                raise ValueError("Too many activities; upload smaller export parts")
                except (ValueError, TypeError, AttributeError):
                    warning(name, "Could not read Garmin activity summaries")
                if len(rows) > MAX_ACTIVITIES:
                    raise ValueError("Too many activities; upload smaller export parts")
            source_note = 'Garmin activity summaries. FIT originals in this export are not counted again. Wellness and sleep data are not imported yet.'
            if not summary_files:
                file.seek(0)
                source_note = 'Recorded FIT session summaries from ZIP.'
                for name, data in archive_members(file, 'fit', [0, 0]):
                    try:
                        rows.extend(fit_activities(data, name))
                    except (ValueError, TypeError, KeyError, fitdecode.FitError):
                        warning(name, "Could not read a complete FIT activity")
                    if len(rows) > MAX_ACTIVITIES:
                        raise ValueError("Too many activities; upload smaller export parts")
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError):
            raise ValueError("Could not open ZIP; check that the export is complete and unencrypted") from None
    if not rows:
        raise ValueError("No supported activities found. Use the full Garmin export, its activity ZIP, or original FIT files.")
    unique = {r['identity']: r for r in rows}
    return dict(filename=filename, file_hash=digest.hexdigest(), activities=list(unique.values()),
                repeated=len(rows) - len(unique), failed=failed, warnings=warnings, source_note=source_note)


def classify_import(session, preview):
    existing = list(session.scalars(select(ImportedActivity)).all())
    identities = {a.identity for a in existing}
    starts = {a.content.get('start_utc') for a in existing}
    counts = dict(new=0, existing=preview['repeated'], overlaps=0)
    classified = []
    for row in preview['activities']:
        if row['identity'] in identities:
            status = 'existing'
        elif row.get('start_utc') and row['start_utc'] in starts:
            status = 'overlaps'
        else:
            status = 'new'
        counts[status] += 1
        classified.append({**row, 'status': status})
        starts.add(row.get('start_utc'))
    dates = sorted(r['activity_date'] for r in classified)
    return dict(**counts, found=len(classified), failed=preview['failed'], warnings=preview['warnings'],
                source_note=preview['source_note'], filename=preview['filename'],
                start=dates[0], end=dates[-1], activities=classified[:100])


def apply_import(session, preview, *, keep_overlaps=False):
    # Reclassify against the current DB on acceptance, including other recent uploads.
    saved = list(session.scalars(select(ImportedActivity)).all())
    existing = {a.identity for a in saved}
    starts = {a.content.get('start_utc') for a in saved}
    counts = dict(added=0, existing=preview['repeated'], overlaps=0, failed=preview['failed'])
    batch = ActivityImport(filename=preview['filename'], file_hash=preview['file_hash'], result={})
    session.add(batch)
    session.flush()
    for row in preview['activities']:
        if row['identity'] in existing:
            counts['existing'] += 1
            continue
        if not keep_overlaps and row.get('start_utc') and row['start_utc'] in starts:
            counts['overlaps'] += 1
            continue
        session.add(ImportedActivity(identity=row['identity'], import_id=batch.id,
                    activity_date=date.fromisoformat(row['activity_date']), sport=row['sport'], content=row))
        existing.add(row['identity'])
        starts.add(row.get('start_utc'))
        counts['added'] += 1
    batch.result = dict(**counts, warnings=preview['warnings'], source_note=preview['source_note'])
    return counts


def history(session, *, start=None, end=None, sport=None, page=0):
    query = select(ImportedActivity).order_by(ImportedActivity.activity_date.desc(), ImportedActivity.identity)
    if start:
        query = query.where(ImportedActivity.activity_date >= start)
    if end:
        query = query.where(ImportedActivity.activity_date <= end)
    if start and end and start > end:
        raise ValueError("Start date must be before end date")
    if sport:
        query = query.where(ImportedActivity.sport == sport)
    rows = list(session.scalars(query).all())
    running = [r for r in rows if r.sport in {'running', 'treadmill_running', 'trail_running', 'track_running'}]
    distance = [r.content['distance_m'] for r in running if r.content.get('distance_m') is not None]
    elapsed = [r.content['elapsed_s'] for r in rows if r.content.get('elapsed_s') is not None]
    imports = list(session.scalars(select(ActivityImport).order_by(ActivityImport.created_at.desc(), ActivityImport.id.desc()).limit(10)).all())
    sports = sorted(set(session.scalars(select(ImportedActivity.sport).distinct()).all()))
    return dict(count=len(rows), running_km=sum(distance) / 1000 if distance else None,
                distance_coverage=f"{len(distance)}/{len(running)} runs", elapsed_hours=sum(elapsed) / 3600 if elapsed else None,
                duration_coverage=f"{len(elapsed)}/{len(rows)} activities", sports=sports,
                start=min((r.activity_date for r in rows), default=None), end=max((r.activity_date for r in rows), default=None),
                activities=[dict(id=str(r.id), **r.content) for r in rows[page * 100:(page + 1) * 100]],
                imports=[dict(filename=r.filename, created_at=r.created_at, **r.result) for r in imports])
