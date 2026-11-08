"""Bounded local audit trail. Never pass free text, headers or request bodies here."""

import json
import logging
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from uuid import uuid4


class AuditLog:
    def __init__(self, directory):
        directory.mkdir(parents=True, exist_ok=True)
        self.logger = logging.getLogger("world.audit." + uuid4().hex)
        self.logger.propagate = False
        self.logger.setLevel(logging.INFO)
        self.handler = RotatingFileHandler(
            directory / "audit.jsonl", maxBytes=1_000_000, backupCount=5, encoding="utf-8"
        )
        self.logger.addHandler(self.handler)

    def event(self, event, **fields):
        allowed = {
            "request_id",
            "method",
            "route",
            "status",
            "duration_ms",
            "analysis_id",
            "outcome",
            "count",
            "stage",
            "phase",
        }
        if not fields.keys() <= allowed:
            raise ValueError("Unexpected audit fields")
        self.logger.info(
            json.dumps(
                {"timestamp": datetime.now(timezone.utc).isoformat(), "event": event, **fields},
                separators=(",", ":"),
            )
        )

    def close(self):
        self.logger.removeHandler(self.handler)
        self.handler.close()
