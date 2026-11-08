import secrets
from pathlib import Path

root = Path(__file__).resolve().parents[1]
target = root / ".env"
if target.exists():
    raise SystemExit(".env already exists; it was not overwritten.")
target.write_text(
    (root / ".env.example").read_text().replace("GENERATE_WITH_SETUP_SCRIPT", secrets.token_urlsafe(40)),
    encoding="utf-8",
)
target.chmod(0o600)
print("Created .env with a random app token. Local AI and SQLite are configured. No paid API is enabled.")
