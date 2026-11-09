"""Data-preserving upgrades through v0.4.1; old media is never marked redacted.

Stop the server before running. SQLite DDL uses an explicit transaction so a
failed table rebuild restores the original table. MySQL ALTERs are resumable.
"""

from sqlalchemy import MetaData, inspect, text
from sqlalchemy.schema import CreateTable

from .models import Analysis, Base, CaptureSession, Question, QueueControl

QUESTION_FIELDS = {"session_id", "language", "outcome", "expires_at"}


def _sqlite_questions(engine):
    with engine.connect() as connection:
        connection.exec_driver_sql("PRAGMA foreign_keys=ON")
        connection.commit()
        # Explicit BEGIN is essential with sqlite3's legacy transaction mode:
        # otherwise CREATE/DROP could commit independently of the data copy.
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        try:
            inspector = inspect(connection)
            columns = {c["name"]: c for c in inspector.get_columns("questions")}
            if QUESTION_FIELDS <= columns.keys() and columns["analysis_id"]["nullable"]:
                connection.commit()
                return
            expected = {"id", "analysis_id", "question", "answer", "created_at"}
            if columns.keys() != expected:
                raise RuntimeError("Unexpected questions schema; migration stopped without changing it.")
            # Do not silently discard extensions absent from this release's model.
            for table in inspector.get_table_names():
                if any(fk["referred_table"] == "questions" for fk in inspector.get_foreign_keys(table)):
                    raise RuntimeError("Questions has incoming foreign keys; manual migration required.")
            if inspector.get_unique_constraints("questions") or inspector.get_check_constraints("questions"):
                raise RuntimeError("Custom questions constraints require manual migration.")
            if connection.exec_driver_sql(
                "SELECT 1 FROM sqlite_master WHERE type='trigger' AND tbl_name='questions'"
            ).first():
                raise RuntimeError("Custom questions triggers require manual migration.")
            indexes = connection.exec_driver_sql(
                "SELECT name, sql FROM sqlite_master WHERE type='index' AND tbl_name='questions' AND sql IS NOT NULL"
            ).all()
            old_count = connection.exec_driver_sql("SELECT COUNT(*) FROM questions").scalar_one()
            metadata = MetaData()
            CaptureSession.__table__.to_metadata(metadata)
            Analysis.__table__.to_metadata(metadata)
            temporary = Question.__table__.to_metadata(metadata, name="questions_v041")
            connection.execute(CreateTable(temporary))
            connection.exec_driver_sql("""
                INSERT INTO questions_v041
                    (id, session_id, analysis_id, question, answer, language, outcome, created_at, expires_at)
                SELECT q.id, a.session_id, q.analysis_id, q.question, q.answer,
                    NULL, 'answered', q.created_at, COALESCE(a.expires_at, q.created_at)
                FROM questions q JOIN analyses a ON a.id=q.analysis_id
            """)
            copied = connection.exec_driver_sql("SELECT COUNT(*) FROM questions_v041").scalar_one()
            if copied != old_count:
                raise RuntimeError("An answer has no source; migration stopped to preserve every old row.")
            connection.exec_driver_sql("DROP TABLE questions")
            connection.exec_driver_sql("ALTER TABLE questions_v041 RENAME TO questions")
            # Preserve custom indexes, then install any new application indexes.
            for _, sql in indexes:
                connection.exec_driver_sql(sql)
            existing = {name for name, _ in indexes}
            for index in Question.__table__.indexes:
                if index.name not in existing:
                    index.create(connection)
            if connection.exec_driver_sql("PRAGMA foreign_key_check(questions)").first():
                raise RuntimeError("Question foreign-key verification failed; migration rolled back.")
            connection.commit()
        except BaseException:
            connection.rollback()
            raise


def _mysql_questions(engine):
    # MySQL DDL commits implicitly. Every step may safely be retried after an
    # interruption; keep original columns/rows in place throughout the upgrade.
    additions = {
        "session_id": "VARCHAR(36) NULL",
        "language": "VARCHAR(8) NULL",
        "outcome": "VARCHAR(16) NOT NULL DEFAULT 'answered'",
        "expires_at": "DATETIME NULL",
    }
    with engine.connect() as connection:
        columns = {c["name"]: c for c in inspect(connection).get_columns("questions")}
        for name, definition in additions.items():
            if name not in columns:
                connection.exec_driver_sql(f"ALTER TABLE questions ADD COLUMN {name} {definition}")
        if not columns["analysis_id"]["nullable"]:
            connection.exec_driver_sql("ALTER TABLE questions MODIFY COLUMN analysis_id VARCHAR(36) NULL")
        connection.exec_driver_sql("""
            UPDATE questions q LEFT JOIN analyses a ON a.id=q.analysis_id
            SET q.session_id=COALESCE(q.session_id,a.session_id),
                q.expires_at=COALESCE(q.expires_at,a.expires_at,q.created_at)
            WHERE q.session_id IS NULL OR q.expires_at IS NULL
        """)
        connection.commit()
        if connection.exec_driver_sql(
            "SELECT 1 FROM questions WHERE session_id IS NULL OR expires_at IS NULL LIMIT 1"
        ).first():
            raise RuntimeError("An answer has no session or expiry; original rows retained. Repair before retrying.")
        columns = {c["name"]: c for c in inspect(connection).get_columns("questions")}
        if columns["session_id"]["nullable"]:
            connection.exec_driver_sql("ALTER TABLE questions MODIFY COLUMN session_id VARCHAR(36) NOT NULL")
        if columns["expires_at"]["nullable"]:
            connection.exec_driver_sql("ALTER TABLE questions MODIFY COLUMN expires_at DATETIME NOT NULL")
        foreign_keys = inspect(connection).get_foreign_keys("questions")
        if not any(fk["constrained_columns"] == ["session_id"] for fk in foreign_keys):
            connection.exec_driver_sql(
                "ALTER TABLE questions ADD CONSTRAINT fk_questions_session "
                "FOREIGN KEY (session_id) REFERENCES capture_sessions(id) ON DELETE CASCADE"
            )
        existing = {i["name"] for i in inspect(connection).get_indexes("questions")}
        for index in Question.__table__.indexes:
            if index.name not in existing:
                index.create(connection)
        connection.commit()


def initialize_schema(engine):
    Base.metadata.create_all(engine)
    additions = {
        "capture_sessions": {
            "owner_id": "VARCHAR(36) NULL REFERENCES accounts(id)" if engine.dialect.name == "sqlite" else "VARCHAR(36) NULL",
            "admin_view_allowed": "BOOLEAN NOT NULL DEFAULT 0",
            "consent": "VARCHAR(16) NOT NULL DEFAULT 'pending'",
            "consent_at": "DATETIME NULL",
            "cloud_allowed": "BOOLEAN NOT NULL DEFAULT 0",
            "consent_version": "VARCHAR(32) NOT NULL DEFAULT '2026-10-v1'",
            "generation": "INTEGER NOT NULL DEFAULT 0",
            "stopped_at": "DATETIME NULL",
        },
        "analyses": {
            "request_options": "JSON NULL",
            "privacy_state": "VARCHAR(16) NOT NULL DEFAULT 'legacy'",
            "embedding": "JSON NULL",
            "embedding_model": "VARCHAR(200) NULL",
            "expires_at": "DATETIME NULL",
        },
    }
    for table, columns in additions.items():
        existing = {c["name"] for c in inspect(engine).get_columns(table)}
        with engine.begin() as connection:
            for name, declaration in columns.items():
                if name not in existing:
                    connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {declaration}"))
    with engine.begin() as connection:
        inspector = inspect(connection)
        if engine.dialect.name in ("mysql", "mariadb") and not any(
            fk["constrained_columns"] == ["owner_id"] for fk in inspector.get_foreign_keys("capture_sessions")
        ):
            connection.exec_driver_sql(
                "ALTER TABLE capture_sessions ADD CONSTRAINT fk_capture_owner "
                "FOREIGN KEY (owner_id) REFERENCES accounts(id)"
            )
        # Create the index for existing installations as well as fresh databases.
        if not any(index["column_names"] == ["owner_id"] for index in inspect(connection).get_indexes("capture_sessions")):
            connection.exec_driver_sql("CREATE INDEX ix_capture_sessions_owner_id ON capture_sessions (owner_id)")
    if engine.dialect.name == "sqlite":
        _sqlite_questions(engine)
    elif engine.dialect.name in ("mysql", "mariadb"):
        _mysql_questions(engine)
    else:
        raise RuntimeError("Schema upgrade supports SQLite and MySQL only.")
    with engine.begin() as connection:
        if connection.execute(text("SELECT id FROM queue_control WHERE id=1")).first() is None:
            connection.execute(QueueControl.__table__.insert().values(id=1))
