"""Configure the MySQL URL without printing credentials."""

from getpass import getpass
from pathlib import Path

from sqlalchemy.engine import URL

root = Path(__file__).resolve().parents[1]
target = root / ".env"
if not target.exists():
    raise SystemExit("Run python scripts/setup_env.py first.")
host = input("MySQL host [127.0.0.1]: ").strip() or "127.0.0.1"
port = int(input("MySQL port [3306]: ").strip() or "3306")
database = input("Database [describes_world]: ").strip() or "describes_world"
username = input("Username [world_app]: ").strip() or "world_app"
password = getpass("Application-user password (hidden): ")
if not password:
    raise SystemExit("A database password is required.")
url = URL.create(
    "mysql+mysqlconnector",
    username=username,
    password=password,
    host=host,
    port=port,
    database=database,
    query={"charset": "utf8mb4"},
)
lines = [
    line for line in target.read_text(encoding="utf-8").splitlines() if not line.startswith("DATABASE_URL=")
]
lines.insert(0, "DATABASE_URL=" + url.render_as_string(hide_password=False))
target.write_text("\n".join(lines) + "\n", encoding="utf-8")
print("Database configuration saved; password encoded and not displayed.")
