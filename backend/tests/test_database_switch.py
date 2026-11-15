from datetime import datetime, timedelta

import pytest
from dotenv import dotenv_values
from sqlalchemy import create_engine, event, select
from sqlalchemy.engine import URL, make_url
from sqlalchemy.orm import Session, sessionmaker

from app.accounts import AccountAuth, new_account
from app.models import (
    Account,
    AccountLogin,
    Analysis,
    CaptureSession,
    NoticeReference,
    Question,
    QueueControl,
)
from app.schema_upgrade import initialize_schema
from scripts.configure_database import copy_database, save_database_url


@pytest.fixture
def databases(tmp_path):
    original = create_engine(f"sqlite:///{tmp_path / 'original.db'}")
    destination = create_engine(f"sqlite:///{tmp_path / 'target.db'}")

    @event.listens_for(destination, "connect")
    def foreign_keys(connection, record):
        connection.execute("PRAGMA foreign_keys=ON")

    initialize_schema(original)
    now = datetime(2026, 11, 9, 18)
    expiry = now + timedelta(minutes=15)
    with Session(original) as db, db.begin():
        account = new_account("hussein", "test-only-long-password", "user")
        db.add(account)
        db.flush()
        db.add(CaptureSession(id="session", owner_id=account.id, consent="allowed", created_at=now))
        db.flush()
        db.add(Analysis(id="frame", session_id="session", request_id="request", sequence=1,
                        status="completed", mode="local", model="test", revision="1", captured_at=now,
                        image_path="frame.jpg", image_sha256="a" * 64, expires_at=expiry,
                        result={"readable_text": ["مخرج", "Entrée"]}, embedding=[0.2, 0.8]))
        db.flush()
        db.add(NoticeReference(session_id="session", name_key="a" * 64, name="Lab schedule",
                               before_id="frame", language="fr", updated_at=now))
        db.add(Question(id="question", session_id="session", analysis_id="frame", question="Que dit le panneau ?",
                        answer="Entrée", language="fr", created_at=now, expires_at=expiry))
    yield original, destination
    original.dispose()
    destination.dispose()


def test_copy_keeps_users_and_typed_session_data(databases):
    original, destination = databases
    login = AccountAuth(sessionmaker(original, expire_on_commit=False))
    token, _, _ = login.login("hussein", "test-only-long-password", "client")

    counts = copy_database(original, destination)
    assert counts == {"accounts": 1, "account_logins": 1, "capture_sessions": 1,
                      "analyses": 1, "questions": 1, "notice_references": 1, "pending_deletions": 0}
    for model in (Account, AccountLogin, CaptureSession, Analysis, NoticeReference, Question, QueueControl):
        with original.connect() as src, destination.connect() as dest:
            assert dest.execute(select(model.__table__)).all() == src.execute(select(model.__table__)).all()
    copied_login = AccountAuth(sessionmaker(destination, expire_on_commit=False))
    assert copied_login.authenticate(token.encode()).role == "user"
    assert copied_login.login("hussein", "test-only-long-password", "client")[1].username == "hussein"

    with pytest.raises(RuntimeError, match="destination already contains"):
        copy_database(original, destination)


def test_copy_failure_rolls_back_rows_in_every_table(databases):
    original, destination = databases

    @event.listens_for(destination, "before_cursor_execute")
    def fail_after_copying_accounts(connection, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO analyses"):
            raise RuntimeError("simulated copy failure")

    with pytest.raises(RuntimeError, match="simulated copy failure"):
        copy_database(original, destination)
    with destination.connect() as connection:
        assert connection.execute(select(Account.__table__)).all() == []
        assert connection.execute(select(CaptureSession.__table__)).all() == []
        assert connection.scalar(select(QueueControl.id)) == 1
    with original.connect() as connection:
        assert connection.scalar(select(Analysis.id)) == "frame"


def test_cutover_preserves_other_settings_and_encodes_password(tmp_path):
    path = tmp_path / ".env"
    original = b"# WorldLens\r\nDATABASE_URL=sqlite:///world.db\r\nAUTH_MODE=accounts\r\nALLOW_ACCOUNT_SIGNUP=true\r\n"
    path.write_bytes(original)
    url = URL.create("mysql+mysqlconnector", username="worldlens_app", password="test#@:/+% pass",
                     host="127.0.0.1", port=3306, database="worldlens", query={"charset": "utf8mb4"})
    save_database_url(path, original, url)
    configured = dotenv_values(path)
    assert make_url(configured["DATABASE_URL"]) == url
    assert configured["AUTH_MODE"] == "accounts"
    assert configured["ALLOW_ACCOUNT_SIGNUP"] == "true"

    with pytest.raises(OSError, match="changed during setup"):
        save_database_url(path, original, url)
