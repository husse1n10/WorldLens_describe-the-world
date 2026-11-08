import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.config import Settings  # noqa: E402
from app.models import QueueControl
from app.schema_upgrade import initialize_schema

engine = create_engine(Settings().database_url.get_secret_value())
initialize_schema(engine)
with Session(engine) as db:
    if not db.get(QueueControl, 1):
        db.add(QueueControl(id=1))
        db.commit()
engine.dispose()
print(f"{engine.dialect.name} v0.4.2 tables are ready. Existing rows were preserved.")
