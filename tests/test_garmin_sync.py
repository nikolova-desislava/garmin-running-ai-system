from datetime import date
import json
import pytest
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import sessionmaker
from garmin_training.db.base import Base
from garmin_training.db.models import ImportedActivity, ActivityImport
from garmin_training import garmin_sync as gs
from garmin_training.web_api import Application

@pytest.fixture
def factory(tmp_path, monkeypatch):
    monkeypatch.setattr(gs,'api_key',lambda:'synthetic-secret')
    engine=create_engine(f'sqlite:///{tmp_path / "sync.sqlite"}')
    Base.metadata.create_all(engine)
    yield sessionmaker(engine)
    engine.dispose()

def row(identity=123, **changes):
    return dict(activityId=identity,activityName='Synthetic run',activityType={'typeKey':'running'},
        startTimeGMT='2026-10-10 07:00:00',startTimeLocal='2026-10-10 10:00:00',
        distance=5000,duration=1800,elapsedDuration=1900,movingDuration=1790,averageHR=140,**changes)

def test_api_units_and_timezone():
    r=gs.normalize(row())
    assert r['distance_m']==5000 and r['timer_s']==1800 and r['elapsed_s']==1900
    assert r['identity']=='garmin:123' and r['start_utc']=='2026-10-10T07:00:00+00:00'
    assert r['activity_date']=='2026-10-10' and r['source']=='Garmin API'

def test_pagination_and_local_date_filter(monkeypatch):
    calls=[]
    monkeypatch.setattr(gs,'api_key',lambda:'fake')
    def request(path,auth,**kw):
        calls.append(kw)
        if kw.get('method')=='POST': return b'a.b.c'
        return json.dumps([row(i) for i in range(100)] if kw['params']['start']==0 else [row(100)]).encode()
    monkeypatch.setattr(gs,'request',request)
    assert len(gs.fetch_activities(date(2026,10,1),date(2026,10,31)))==101
    assert calls[2]['params']['start']==100
    assert calls[1]['params']['startDate']=='2026-10-01'

def test_sync_is_idempotent_refreshes_and_fetches_comparison(factory,monkeypatch):
    calls=[]
    def fetch(start,end):
        calls.append((start,end))
        r=gs.normalize(row());r['distance_m']=5000 if len(calls)==1 else 6000
        return [r]
    monkeypatch.setattr(gs,'fetch_activities',fetch)
    app=Application(factory)
    payload={'start':'2026-10-01','end':'2026-10-28'}
    assert app.post('/api/reports/sync',payload)['added']==1
    assert calls==[(date(2026,9,3),date(2026,10,28))]
    assert app.post('/api/reports/sync',payload)['cached']
    assert len(calls)==1
    assert app.post('/api/reports/sync',{**payload,'force':True})['updated']==1
    with factory() as s:
        assert s.scalar(select(func.count()).select_from(ImportedActivity))==1
        assert s.scalar(select(ImportedActivity)).content['distance_m']==6000
    result=app.get('/api/reports/overview',{'start':['2026-10-01'],'end':['2026-10-28']})
    assert result['summary']['running_km']==6
    assert not result['sync']['needs_sync'] and result['sync']['last_sync']
    assert 'synthetic-secret' not in json.dumps(result)

def test_failed_fetch_keeps_saved_data(factory,monkeypatch):
    with factory.begin() as s: gs.save_activities(s,[gs.normalize(row())],date(2026,9,3),date(2026,10,28))
    def fail(*a): raise ValueError('network unavailable')
    monkeypatch.setattr(gs,'fetch_activities',fail)
    with pytest.raises(ValueError): gs.sync(factory,date(2026,10,1),date(2026,10,28),force=True)
    with factory() as s:
        assert s.scalar(select(func.count()).select_from(ActivityImport))==1
        assert s.scalar(select(func.count()).select_from(ImportedActivity))==1

def test_empty_sync_is_cached_and_demo_never_connects(factory,monkeypatch):
    monkeypatch.setattr(gs,'fetch_activities',lambda *args:[])
    assert gs.sync(factory,date(2026,10,1),date(2026,10,28))['added']==0
    assert gs.sync(factory,date(2026,10,1),date(2026,10,28))['cached']
    with pytest.raises(ValueError,match='demo'):
        Application(factory,demo=True).post('/api/reports/sync',{'start':'2026-10-01','end':'2026-10-28'})

def test_repeated_page_fails_without_truncating(monkeypatch):
    monkeypatch.setattr(gs,'api_key',lambda:'fake')
    monkeypatch.setattr(gs,'request',lambda *a,**kw: b'a.b.c' if kw.get('method')=='POST' else json.dumps([row(i) for i in range(100)]).encode())
    with pytest.raises(ValueError,match='repeated'): gs.fetch_activities(date(2026,10,1),date(2026,10,28))

def test_overlap_does_not_double_count(factory):
    first=gs.normalize(row());first['identity']='fit:example'
    with factory.begin() as s: gs.save_activities(s,[first],date(2026,10,1),date(2026,10,28))
    with factory.begin() as s:
        assert gs.save_activities(s,[gs.normalize(row())],date(2026,10,1),date(2026,10,28))['overlaps']==1
        assert s.scalar(select(func.count()).select_from(ImportedActivity))==1
