from datetime import date
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from garmin_training.db.base import Base
from garmin_training.activity_import import apply_import
from garmin_training.training_overview import overview
from garmin_training.web_api import Application

@pytest.fixture
def factory(tmp_path):
    engine = create_engine(f'sqlite:///{tmp_path / "overview.sqlite"}')
    Base.metadata.create_all(engine)
    yield sessionmaker(engine)
    engine.dispose()

def add(factory, rows):
    activities = [dict(identity=f'test:{i}', name='Test activity', sport=sport,
        activity_date=day, start_utc=None, source='Synthetic', date_basis='recorded local time',
        timer_s=seconds, elapsed_s=9999, distance_m=distance) for i,(day,sport,seconds,distance) in enumerate(rows)]
    with factory.begin() as session:
        apply_import(session, dict(filename='synthetic', file_hash='x'*64, activities=activities,
            repeated=0, failed=0, warnings=[], source_note='test'))

def test_complete_weeks_previous_period_and_distinct_days(factory):
    add(factory, [('2026-09-07','running',1800,5000), ('2026-10-05','running',3600,10000),
        ('2026-10-05','strength_training',1800,0), ('2026-11-01','trail_running',2400,6000),
        ('2026-11-02','running',100,100)])
    with factory() as session:
        result = overview(session,today=date(2026,11,7))
    assert (result['start'],result['end']) == (date(2026,10,5),date(2026,11,1))
    assert (result['previous_start'],result['previous_end']) == (date(2026,9,7),date(2026,10,4))
    assert result['summary']['sessions']==3
    assert result['summary']['active_days']==2
    assert result['summary']['time_s']==7800  # timer, never elapsed
    assert result['summary']['running_km']==16
    assert result['previous']['sessions']==1
    assert len(result['weeks'])==4 and result['weeks'][1]['sessions']==0
    assert all(not w['partial'] for w in result['weeks'])
    assert sum(x['time_s'] or 0 for x in result['mix'])==7800

def test_filters_partial_weeks_missing_and_zero_measurements(factory):
    add(factory,[('2026-10-06','running',None,None),('2026-10-07','trail_running',0,0),
                 ('2026-10-08','strength_training',900,0)])
    with factory() as session:
        r=overview(session,start=date(2026,10,6),end=date(2026,10,14),sport='running')
        strength=overview(session,start=date(2026,10,6),end=date(2026,10,14),sport='strength_training')
        missing=overview(session,start=date(2026,10,6),end=date(2026,10,6))
        empty=overview(session,start=date(2026,1,1),end=date(2026,1,7))
        with pytest.raises(ValueError): overview(session,start=date(2026,11,7),end=date(2026,11,1))
    assert r['summary']['sessions']==2 and r['summary']['time_known']==1
    assert r['summary']['time_s']==0 and r['summary']['distance_known']==1
    assert all(w['partial'] for w in r['weeks'])
    assert strength['summary']['sessions']==1
    assert missing['summary']['time_s'] is None and missing['summary']['running_km'] is None
    assert empty['summary']['sessions']==0 and empty['summary']['time_s']==0

def test_endpoint_serialization_and_statistics_cover_all_rows(factory):
    add(factory,[('2026-10-06','running',60,100)]*105)
    response=Application(factory).get('/api/reports/overview',{'start':['2026-10-01'],'end':['2026-10-31']})
    assert response['summary']['sessions']==105
    assert len(response['activities'])==105
    assert response['start']=='2026-10-01'
    assert response['summary']['time_s']==6300
