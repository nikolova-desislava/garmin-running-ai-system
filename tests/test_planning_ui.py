from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from streamlit.testing.v1 import AppTest

from garmin_training.db.base import Base
from garmin_training.planning_lifecycle import accept_plan_version, create_plan_draft
from test_planning_lifecycle import sample_plan


def test_accepted_plan_renders_after_database_session_closes(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'ui.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        draft = create_plan_draft(session, sample_plan(), rendered_markdown="# Test plan")
        accept_plan_version(session, draft.id)
        session.commit()
    monkeypatch.setattr("garmin_training.db.create_db_engine", lambda: engine)
    app = AppTest.from_file(Path(__file__).resolve().parents[1] / "streamlit_app.py").run(timeout=20)
    assert not app.exception
    assert any(item.value == "Accepted plan · v1" for item in app.subheader)
    assert any(item.label == "Save session outcome" for item in app.button)
    next(item for item in app.selectbox if item.label == "Outcome").select("skipped").run()
    assert not app.exception
    assert not any(item.label == "Actual duration (minutes)" for item in app.number_input)
    assert not any(item.label == "Perceived exertion (RPE)" for item in app.selectbox)
    engine.dispose()
