from datetime import date, datetime, timezone
from io import BytesIO
import importlib.util
import json
from pathlib import Path
import struct
from uuid import uuid4
from zipfile import ZipFile

import fitdecode.utils
import pytest
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import sessionmaker
from garmin_training.db.base import Base
from garmin_training.db.models import ImportedActivity, RunDetail
from garmin_training import run_details as rd
from garmin_training.garmin_sync import save_activities
from garmin_training.web_api import Application


def synthetic_fit():
    start=1162310400
    body=bytearray()
    def message(number, fields, values):
        body.extend(bytes([0x40,0,0])+struct.pack('<H',number)+bytes([len(fields)]))
        body.extend(b''.join(bytes((num,size,kind)) for num,size,kind,fmt in fields))
        body.extend(b'\x00'+b''.join(struct.pack('<'+field[3],v) for field,v in zip(fields,values)))
    for i in range(26):
        message(20,[(253,4,0x86,'I'),(5,4,0x86,'I'),(6,2,0x84,'H'),(3,1,2,'B'),(2,2,0x84,'H'),(4,1,2,'B')],
                [start+i*30,i*10000,3333,140+i,2450+i*5,85])
    for i,dist in enumerate((1000,1000,500)):
        message(19,[(7,4,0x86,'I'),(8,4,0x86,'I'),(9,4,0x86,'I'),(15,1,2,'B'),(16,1,2,'B'),(21,2,0x84,'H')],
                [dist*300,dist*290,dist*100,145+i*5,155+i*5,10])
    message(18,[(2,4,0x86,'I'),(7,4,0x86,'I'),(8,4,0x86,'I'),(9,4,0x86,'I'),(5,1,0,'B'),(16,1,2,'B'),(17,1,2,'B'),(22,2,0x84,'H'),(23,2,0x84,'H')],
            [start,750000,725000,250000,1,152,165,25,20])
    raw=struct.pack('<BBHI4s',12,0x20,100,len(body),b'.FIT')+body
    return raw+struct.pack('<H',fitdecode.utils.compute_crc(raw))


def test_real_fit_decoding_units_laps_and_kilometres():
    result=rd.decode_fit(synthetic_fit())
    assert result['summary']['distance_m']==2500
    assert result['summary']['timer_s']==725 and result['summary']['elapsed_s']==750
    assert len(result['points'])==26 and len(result['laps'])==3
    assert result['points'][0]['elevation_m']==-10  # below sea level is valid
    assert result['points'][0]['cadence_spm']==170
    assert result['points'][0]['pace_s_km']==pytest.approx(300.03,abs=.01)
    assert [s['distance_m'] for s in result['kilometres']]==[1000,1000,500]
    assert result['kilometres'][0]['elapsed_s']==300
    assert result['kilometres'][0]['avg_hr']==pytest.approx(145)
    assert result['kilometres'][-1]['partial']
    assert 'recap' not in result
    damaged=bytearray(synthetic_fit());damaged[-1]^=1
    with pytest.raises(ValueError):rd.decode_fit(damaged)


def test_pauses_gaps_missing_distance_and_hr():
    p=[dict(elapsed_s=t,distance_m=d,hr=h) for t,d,h in [(0,0,140),(30,500,150),(60,1000,160),(90,1000,160),(120,1500,170)]]
    rows,note=rd.kilometre_splits(p,0,1500)
    assert rows[0]['elapsed_s']==60 and rows[1]['elapsed_s']==60
    assert 'pauses' in note
    p[2]['distance_m']=None
    assert rd.kilometre_splits(p,0,1500)[0]==[]
    p[2]['distance_m']=1000;p[-1]['elapsed_s']=200
    assert rd.kilometre_splits(p,0,1500)[0]==[]
    p[-1]['elapsed_s']=120
    for point in p:point['hr']=None
    assert rd.kilometre_splits(p,0,1500)[0][0]['avg_hr'] is None
    p[-1]['distance_m']=50
    assert rd.kilometre_splits(p,0,1500)[0]==[]


@pytest.fixture
def factory(tmp_path):
    engine=create_engine(f'sqlite:///{tmp_path / "details.sqlite"}')
    Base.metadata.create_all(engine)
    factory=sessionmaker(engine)
    row=dict(identity='garmin:123',name='Synthetic run',sport='running',activity_date='2026-11-01',
             start_utc='2026-11-01T00:00:00+00:00',source='Garmin API',distance_m=2500,timer_s=725,elapsed_s=750)
    with factory.begin() as session:save_activities(session,[row],date(2026,11,1),date(2026,11,1))
    yield factory
    engine.dispose()


def test_cache_refresh_invalidation_and_failed_refresh(factory,monkeypatch):
    calls=[]
    def download(identity):calls.append(identity);return rd.decode_fit(synthetic_fit())
    monkeypatch.setattr(rd,'download_details',download)
    with factory() as s:identity=str(s.scalar(select(ImportedActivity.id)))
    app=Application(factory)
    first=app.post('/api/reports/run',{'activity_id':identity})
    assert not first['cached']
    assert app.post('/api/reports/run',{'activity_id':identity})['cached']
    assert len(calls)==1
    with factory.begin() as s:
        activity=s.get(ImportedActivity,rd.UUID(identity));activity.content={**activity.content,'name':'Edited name'}
    assert not app.post('/api/reports/run',{'activity_id':identity})['cached']
    assert len(calls)==2
    def fail(identity):raise ValueError('offline')
    monkeypatch.setattr(rd,'download_details',fail)
    with pytest.raises(ValueError,match='offline'):app.post('/api/reports/run',{'activity_id':identity,'force':True})
    assert app.post('/api/reports/run',{'activity_id':identity})['cached']
    with factory() as s:assert s.scalar(select(func.count()).select_from(RunDetail))==1


def test_demo_and_unknown_id_do_not_download(factory,monkeypatch):
    def forbidden(*args):raise AssertionError('must not connect')
    monkeypatch.setattr(rd,'download_details',forbidden)
    with factory() as s:identity=str(s.scalar(select(ImportedActivity.id)))
    with pytest.raises(ValueError,match='demo'):rd.detail(factory,identity,demo=True)
    with pytest.raises(ValueError,match='no longer'):rd.detail(factory,str(uuid4()))
    with pytest.raises(ValueError):rd.detail(factory,'bad-id')


def test_download_uses_original_zip_and_blocks_ambiguous_files(monkeypatch):
    monkeypatch.setattr(rd.garmin_sync,'api_key',lambda:'test-key')
    b=BytesIO()
    with ZipFile(b,'w') as z:z.writestr('123_ACTIVITY.fit',synthetic_fit())
    def request(path,auth,**kw):
        if kw.get('method')=='POST':return b'a.b.c'
        assert 'application/octet-stream' in kw['accept']
        return b.getvalue()
    monkeypatch.setattr(rd.garmin_sync,'request',request)
    assert rd.download_details('garmin:123')['point_count']==26
    with pytest.raises(ValueError,match='no Garmin'):rd.download_details('fit:abc')
    with ZipFile(b,'a') as z:z.writestr('second.fit',synthetic_fit())
    with pytest.raises(ValueError,match='one original'):rd.download_details('garmin:123')


def test_migration_matches_model(tmp_path):
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import inspect
    path=Path(__file__).resolve().parents[1]/'migrations/versions/be721ef03456_add_run_details.py'
    spec=importlib.util.spec_from_file_location('detail_migration',path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    engine=create_engine(f'sqlite:///{tmp_path / "migration.sqlite"}')
    with engine.begin() as connection:
        with Operations.context(MigrationContext.configure(connection)):
            module.upgrade()
            assert {c['name'] for c in inspect(connection).get_columns('run_details')}==set(RunDetail.__table__.columns.keys())
            module.downgrade()
    engine.dispose()
