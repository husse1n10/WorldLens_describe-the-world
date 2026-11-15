"""Create a WorldLens account from the laptop's terminal."""

import argparse
import getpass
import sys
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.accounts import new_account
from app.config import Settings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("username")
    parser.add_argument("--role", choices=("user", "admin"), default="user")
    args = parser.parse_args()
    if not sys.stdin.isatty():
        parser.error("Run this command in an interactive terminal.")
    password = getpass.getpass("Password (15–128 characters): ")
    if password != getpass.getpass("Repeat password: "):
        parser.error("Passwords do not match.")
    try:
        account = new_account(args.username, password, args.role)
    except ValueError as exc:
        parser.error(str(exc))

    engine = create_engine(Settings().database_url.get_secret_value())
    try:
        with Session(engine, expire_on_commit=False) as db, db.begin():
            db.add(account)
    except IntegrityError:
        parser.error("This username already exists.")
    except SQLAlchemyError:
        parser.error("Could not create the account. Run scripts/init_db.py and check the database connection.")
    finally:
        engine.dispose()
    print(f"Created {account.role} account {account.username}.")


if __name__ == "__main__":
    main()
