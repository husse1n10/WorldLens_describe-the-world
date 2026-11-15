"""Optional Google Cloud voice with a persistent monthly usage limit."""

import asyncio
import base64
import logging
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

LOCALES = {"en": "en-US", "fr": "fr-FR"}
MAX_INPUT_BYTES = 5_000
MAX_WAV = 4 * 1024 * 1024
TIMEOUT = 6
LOGGER = logging.getLogger(__name__)


def reserve_characters(path: Path, month: str, count: int, limit: int) -> bool:
    # One transaction makes the cap survive restarts and concurrent requests.
    with closing(sqlite3.connect(path, timeout=1)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS usage (month TEXT PRIMARY KEY, characters INTEGER NOT NULL)")
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT characters FROM usage WHERE month = ?", (month,)).fetchone()
        total = (row[0] if row else 0) + count
        if total > limit:
            return False
        db.execute(
            "INSERT INTO usage (month, characters) VALUES (?, ?) "
            "ON CONFLICT(month) DO UPDATE SET characters = excluded.characters",
            (month, total),
        )
        return True


class ChirpVoice:
    def __init__(self, project: str, credentials_file: Path | None, speaker: str, ledger: Path, limit: int):
        self.project = project
        self.credentials_file = credentials_file
        self.speaker = speaker
        self.ledger = ledger
        self.limit = limit
        self.client = None

    async def connect(self):
        import google.auth
        from google.cloud import texttospeech_v1

        options = {"scopes": ["https://www.googleapis.com/auth/cloud-platform"], "quota_project_id": self.project}
        if self.credentials_file:
            credentials, _ = await asyncio.to_thread(
                google.auth.load_credentials_from_file, str(self.credentials_file), **options,
            )
        else:
            credentials, _ = await asyncio.to_thread(google.auth.default, **options)
        self.client = texttospeech_v1.TextToSpeechAsyncClient(credentials=credentials)

    async def audio(self, language: str, text: str) -> str | None:
        locale = LOCALES.get(language)
        if not locale or not text.strip() or len(text.encode("utf-8")) > MAX_INPUT_BYTES:
            return None
        try:
            async with asyncio.timeout(TIMEOUT):
                if self.client is None:
                    await self.connect()
                month = datetime.now(ZoneInfo("America/Los_Angeles")).strftime("%Y-%m")
                # Count attempts before sending. A timeout can still be billed.
                if not await asyncio.to_thread(reserve_characters, self.ledger, month, len(text), self.limit):
                    return None
                response = await self.client.synthesize_speech(
                    request={
                        "input": {"text": text},
                        "voice": {"language_code": locale, "name": f"{locale}-Chirp3-HD-{self.speaker}"},
                        "audio_config": {"audio_encoding": "LINEAR16"},
                    },
                    retry=None,
                    timeout=TIMEOUT,
                )
        except Exception as exc:
            # Provider errors may contain input text or credential details.
            LOGGER.warning("Chirp speech unavailable (%s); using fallback", type(exc).__name__)
            return None
        wav = response.audio_content
        if 44 < len(wav) <= MAX_WAV and wav[:4] == b"RIFF" and wav[8:12] == b"WAVE":
            return base64.b64encode(wav).decode("ascii")
        return None

    async def close(self):
        if self.client is not None:
            await self.client.transport.close()
