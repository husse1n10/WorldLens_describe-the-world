"""Configure MySQL and optionally transfer an existing WorldLens SQLite database."""

import argparse
import os
import re
import sys
from getpass import getpass
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

from sqlalchemy import create_engine, func, inspect, select, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import SQLAlchemyError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.config import Settings  # noqa: E402
from app.models import Base, QueueControl  # noqa: E402
from app.schema_upgrade import initialize_schema  # noqa: E402

DATABASE_SETTING = re.compile(r"^\s*(?:export\s+)?DATABASE_URL\s*=")


def require_empty(connection, tables):
    existing = set(inspect(connection).get_table_names())
    if existing - Base.metadata.tables.keys():
        raise RuntimeError("Choose an empty MySQL database dedicated to WorldLens.")
    for table in tables:
        if table.name in existing and connection.scalar(select(1).select_from(table).limit(1)) is not None:
            raise RuntimeError("The destination already contains WorldLens data. Choose an empty database.")


def copy_database(source, destination):
    queue = QueueControl.__table__
    tables = [table for table in Base.metadata.sorted_tables if table is not queue]
    with source.connect() as incoming:
        incoming.exec_driver_sql("PRAGMA query_only=ON")
        incoming.exec_driver_sql("BEGIN")
        existing = set(inspect(incoming).get_table_names())
        if set(Base.metadata.tables) - existing:
            raise RuntimeError("The SQLite schema needs an upgrade. Run scripts/init_db.py on SQLite first.")

        with destination.connect() as outgoing:
            require_empty(outgoing, tables)
        initialize_schema(destination)

        counts = {}
        with destination.begin() as outgoing:
            outgoing.execute(select(queue.c.id).where(queue.c.id == 1).with_for_update()).scalar_one()
            require_empty(outgoing, tables)
            if outgoing.dialect.name == "mysql" and outgoing.execute(text(
                "SELECT TABLE_NAME FROM information_schema.TABLES "
                "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_TYPE = 'BASE TABLE' AND ENGINE <> 'InnoDB'"
            )).first():
                raise RuntimeError("The destination tables must use InnoDB.")
            for table in tables:
                count = 0
                with incoming.execute(select(table)).mappings() as rows:
                    for batch in rows.partitions(100):
                        outgoing.execute(table.insert(), [dict(row) for row in batch])
                        count += len(batch)
                if outgoing.scalar(select(func.count()).select_from(table)) != count:
                    raise RuntimeError(f"The copied row count did not match for {table.name}.")
                counts[table.name] = count
    return counts


def prompt_mysql_url():
    host = input("MySQL host [127.0.0.1]: ").strip() or "127.0.0.1"
    try:
        port = int(input("MySQL port [3306]: ").strip() or "3306")
    except ValueError:
        raise SystemExit("Enter a MySQL port number between 1 and 65535.") from None
    if not 1 <= port <= 65535:
        raise SystemExit("Enter a MySQL port number between 1 and 65535.")
    database = input("Database [describes_world]: ").strip() or "describes_world"
    username = input("Username [world_app]: ").strip() or "world_app"
    password = getpass("MySQL application-user password (hidden): ")
    if not password:
        raise SystemExit("A database password is required.")
    return URL.create("mysql+mysqlconnector", username=username, password=password, host=host,
                      port=port, database=database, query={"charset": "utf8mb4"})


def save_database_url(path, original, url):
    newline = "\r\n" if b"\r\n" in original else "\n"
    lines = original.decode("utf-8-sig").splitlines(keepends=True)
    retained = "".join(line for line in lines if not DATABASE_SETTING.match(line))
    contents = f"DATABASE_URL={url.render_as_string(hide_password=False)}{newline}{retained}"
    with NamedTemporaryFile(mode="wb", prefix=".env-", dir=path.parent, delete=False) as output:
        temporary = Path(output.name)
    try:
        temporary.write_bytes(contents.encode("utf-8"))
        if path.read_bytes() != original:
            raise OSError(".env changed during setup")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--migrate-sqlite", action="store_true", help="Copy data before switching .env to MySQL.")
    args = parser.parse_args()
    os.chdir(ROOT)
    target = ROOT / ".env"
    if not target.is_file():
        raise SystemExit("Run python scripts/setup_env.py first.")
    original = target.read_bytes()

    source_url = None
    if args.migrate_sqlite:
        if "DATABASE_URL" in os.environ:
            raise SystemExit("Clear the DATABASE_URL environment variable so WorldLens uses .env.")
        source_url = make_url(Settings().database_url.get_secret_value())
        if source_url.get_backend_name() != "sqlite" or not source_url.database or not Path(source_url.database).is_file():
            raise SystemExit("The current .env must point to an existing SQLite database file.")
    url = prompt_mysql_url()

    if source_url is not None:
        backup = ROOT / "upgrade-backups" / f"mysql-{uuid4().hex}" / ".env"
        backup.parent.mkdir(parents=True)
        backup.write_bytes(original)
        source = create_engine(source_url, hide_parameters=True)
        destination = create_engine(url, hide_parameters=True)
        try:
            counts = copy_database(source, destination)
        except RuntimeError as exc:
            raise SystemExit(str(exc)) from None
        except SQLAlchemyError as exc:
            errno = getattr(getattr(exc, "orig", None), "errno", None)
            code = f" (database error {errno})" if isinstance(errno, int) else ""
            raise SystemExit(f"The database copy failed{code}. WorldLens still uses SQLite.") from None
        finally:
            source.dispose()
            destination.dispose()
        print("Copied " + ", ".join(f"{count} {table}" for table, count in counts.items()) + ".")
        print(f"Previous settings backed up to {backup.relative_to(ROOT)}.")

    try:
        save_database_url(target, original, url)
    except OSError:
        message = "Could not replace .env."
        if source_url is not None:
            message += " The MySQL copy is complete. Run this script without --migrate-sqlite to activate it."
        raise SystemExit(message) from None
    print("MySQL connection saved in .env.")


if __name__ == "__main__":
    main()
