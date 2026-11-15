"""Single-process guard shared by admission, revocation and result commits."""

import threading

from fastapi import HTTPException
from sqlalchemy import delete, select

from .azure_read import AZURE_QUESTION_CONSENT_VERSION, AZURE_READ_CONSENT_VERSION, AZURE_SIGN_CONSENT_VERSION
from .azure_vision import AZURE_VISION_CONSENT_VERSION
from .deletion import queue_deletion, retry_deletions
from .models import Analysis, CaptureSession, Question, utcnow

LIFECYCLE_LOCK = threading.RLock()
CONSENT_VERSION = "2026-10-v1"
LOCAL_CONSENT_TEXT = (
    "The phone sends video to this laptop. Detected faces are covered before AI, dashboard "
    "display and saving useful frames. Face detection can miss people. No full video is saved. "
    "Short microphone questions are processed only when you request them and are not retained as audio. Confirm everyone present agrees. Anyone may refuse: stop and delete the session."
)
CONSENT_TEXT = (
    LOCAL_CONSENT_TEXT + " Optional cloud AI sends selected covered images to Hugging Face; local deletion cannot "
    "guarantee deletion by a cloud provider."
)


def require_allowed(db, identifier, *, capture=False, cloud=False, azure_version=None):
    session = db.get(CaptureSession, str(identifier))
    if session is None:
        raise HTTPException(404, "Session not found.")
    if session.consent != "allowed":
        raise HTTPException(403, "Permission is not granted or has been revoked.")
    if capture and session.stopped_at is not None:
        raise HTTPException(409, "Session stopped. Start a new consented session.")
    if cloud:
        azure_scope = session.consent_version in (
            AZURE_READ_CONSENT_VERSION, AZURE_SIGN_CONSENT_VERSION, AZURE_QUESTION_CONSENT_VERSION,
            AZURE_VISION_CONSENT_VERSION,
        )
        if azure_scope or not session.cloud_allowed:
            raise HTTPException(403, "This session has no permission for cloud processing.")
    if azure_version and (session.consent_version != azure_version or not session.cloud_allowed):
        raise HTTPException(403, "This session has no permission for cloud processing.")
    return session


def check_allowed(factory, identifier, **kwargs):
    with LIFECYCLE_LOCK, factory() as db:
        return require_allowed(db, identifier, **kwargs).generation


def revoke(factory, settings, identifier):
    with LIFECYCLE_LOCK, factory.begin() as db:
        session = db.get(CaptureSession, str(identifier))
        if not session:
            raise HTTPException(404, "Session not found.")
        session.consent = "revoked"
        session.generation += 1
        session.stopped_at = utcnow()
        session.cloud_allowed = False
        session.admin_view_allowed = False
        db.execute(delete(Question).where(Question.session_id == str(identifier)))
        rows = list(db.scalars(select(Analysis).where(Analysis.session_id == str(identifier))))
        for row in rows:
            queue_deletion(db, row)
            db.delete(row)
        names = [row.image_path for row in rows]
    with LIFECYCLE_LOCK:
        pending = retry_deletions(factory, settings, identifier)
    return {
        "id": str(identifier),
        "consent": "revoked",
        "deleted_frames": len(names),
        "files_pending_cleanup": pending,
    }
