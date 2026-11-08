"""Exercise an actual v0.4 questions table, including interrupted SQLite DDL."""

from datetime import timedelta
from uuid import uuid4

import pytest
from conftest import TOKEN
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, inspect
from sqlalchemy.orm import Session

from app.config import Settings
from app.main import create_app
from app.models import Analysis, Base, CaptureSession, Question, utcnow
from app.schema_upgrade import initialize_schema


@pytest.fixture
def legacy_database(tmp_path):
    url = "sqlite:///" + str(tmp_path / "legacy.db")
    engine = create_engine(url)

    @event.listens_for(engine, "connect")
    def foreign_keys(connection, record):
        connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    session_id, frame_id, question_id = (str(uuid4()) for _ in range(3))
    now = utcnow()
    expires = now + timedelta(minutes=10)
    with Session(engine) as db:
        db.add(CaptureSession(id=session_id, consent="allowed"))
        db.flush()
        db.add(Analysis(
            id=frame_id, session_id=session_id, request_id=str(uuid4()), sequence=1,
            status="completed", mode="demo", model="synthetic-demo", revision="legacy-rev",
            captured_at=now, image_path="retained.jpg", image_sha256="a" * 64,
            privacy_state="redacted", expires_at=expires, saved=True,
        ))
        db.commit()
    with engine.begin() as connection:
        connection.exec_driver_sql("DROP TABLE questions")
        connection.exec_driver_sql("""
            CREATE TABLE questions (
                id VARCHAR(36) NOT NULL PRIMARY KEY,
                analysis_id VARCHAR(36) NOT NULL REFERENCES analyses(id) ON DELETE CASCADE,
                question TEXT NOT NULL, answer TEXT NOT NULL, created_at DATETIME NOT NULL
            )
        """)
        connection.exec_driver_sql("CREATE INDEX ix_questions_analysis_id ON questions(analysis_id)")
        connection.exec_driver_sql("CREATE INDEX custom_question_date ON questions(created_at)")
        connection.exec_driver_sql(
            "INSERT INTO questions VALUES (?,?,?,?,?)",
            (question_id, frame_id, "Qu’y a-t-il ici ?", "Une tasse bleue.", now),
        )
    yield engine, url, session_id, frame_id, question_id, now, expires
    engine.dispose()


def test_sqlite_upgrade_preserves_answers_and_supports_new_history(legacy_database, tmp_path):
    engine, url, session_id, frame_id, question_id, now, expires = legacy_database
    initialize_schema(engine)
    initialize_schema(engine)
    with Session(engine) as db:
        question = db.get(Question, question_id)
        assert question.question == "Qu’y a-t-il ici ?" and question.answer == "Une tasse bleue."
        assert question.created_at == now and question.expires_at == expires
        assert question.session_id == session_id and question.analysis_id == frame_id
        assert question.language is None and question.outcome == "answered"
        assert db.get(Analysis, frame_id).saved is True
        assert db.get(Analysis, frame_id).image_path == "retained.jpg"
    indexes = {i["name"] for i in inspect(engine).get_indexes("questions")}
    assert {"custom_question_date", "ix_question_history", "ix_questions_expires_at"} <= indexes
    cfg = Settings(_env_file=None, database_url=url, app_token=TOKEN, ai_mode="demo",
                   media_dir=tmp_path / "media", audit_dir=tmp_path / "logs")
    with TestClient(create_app(cfg, start_worker=False), headers={"Authorization": "Bearer " + TOKEN}) as client:
        response = client.post("/questions", json={"session_id": session_id, "question": "red cup"})
        assert response.status_code == 200
        new_id = response.json()["id"]
        assert response.json()["analysis_id"] is None
        history = client.get(f"/sessions/{session_id}/questions").json()["items"]
        assert [q["id"] for q in history] == [new_id, question_id]
    with engine.begin() as connection:
        connection.execute(Analysis.__table__.delete().where(Analysis.id == frame_id))
    with Session(engine) as db:
        assert db.get(Question, question_id) is None
        assert db.get(Question, new_id) is not None


def test_upgrade_failure_after_drop_rolls_back_original_table(legacy_database):
    engine, _, _, _, question_id, _, _ = legacy_database

    def interrupt(connection, cursor, statement, parameters, context, executemany):
        if statement.startswith("ALTER TABLE questions_v041 RENAME"):
            raise RuntimeError("Simulated interruption after dropping the old table")

    event.listen(engine, "before_cursor_execute", interrupt)
    try:
        with pytest.raises(RuntimeError, match="Simulated interruption"):
            initialize_schema(engine)
    finally:
        event.remove(engine, "before_cursor_execute", interrupt)
    assert "questions_v041" not in inspect(engine).get_table_names()
    assert "session_id" not in {c["name"] for c in inspect(engine).get_columns("questions")}
    with engine.connect() as connection:
        assert connection.exec_driver_sql("SELECT id FROM questions").scalar_one() == question_id
    initialize_schema(engine)  # The user can retry safely after the failure.


def test_legacy_answer_without_retention_is_not_given_a_new_lifetime(legacy_database):
    engine, _, _, frame_id, question_id, now, _ = legacy_database
    with engine.begin() as connection:
        connection.execute(Analysis.__table__.update().where(Analysis.id == frame_id).values(expires_at=None))
    initialize_schema(engine)
    with Session(engine) as db:
        assert db.get(Question, question_id).expires_at == now


def test_orphaned_legacy_answer_aborts_instead_of_dropping_data(legacy_database):
    engine, _, _, _, question_id, _, _ = legacy_database
    with engine.connect() as connection:
        connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
        connection.exec_driver_sql("UPDATE questions SET analysis_id='missing-source'")
        connection.commit()
    with pytest.raises(RuntimeError, match="preserve every old row"):
        initialize_schema(engine)
    with engine.connect() as connection:
        assert connection.exec_driver_sql("SELECT id FROM questions").scalar_one() == question_id
    assert "questions_v041" not in inspect(engine).get_table_names()


def test_old_schema_startup_explains_required_upgrade(legacy_database, tmp_path):
    _, url, _, _, _, _, _ = legacy_database
    cfg = Settings(_env_file=None, database_url=url, app_token=TOKEN, ai_mode="demo",
                   media_dir=tmp_path / "media", audit_dir=tmp_path / "logs")
    with pytest.raises(RuntimeError, match="Run scripts/init_db.py"):
        with TestClient(create_app(cfg, start_worker=False)):
            pass
