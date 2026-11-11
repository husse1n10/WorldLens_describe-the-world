"""Blocking database/file operations. Async routes call these in a worker thread.

Each function owns its session; no transaction is held during network inference.
"""

import hashlib
import json
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from .accounts import LEGACY_ACTOR, session_access
from .assistance import scene_speech
from .consent import LIFECYCLE_LOCK, require_allowed
from .models import Analysis, CaptureSession, Question, QueueControl, new_id, utcnow
from .privacy import RedactedFrame
from .schemas import ScanOptions, SceneResult, iso


def serialize(row):
    return {
        name: getattr(row, name)
        for name in (
            "id",
            "session_id",
            "sequence",
            "status",
            "mode",
            "model",
            "revision",
            "saved",
            "result",
            "error",
            "request_options",
            "privacy_state",
        )
    } | {name: iso(getattr(row, name)) for name in ("captured_at", "created_at", "completed_at", "expires_at")}


def model_identity(cfg):
    name = {"demo": "synthetic-demo", "local": cfg.local_vision_model, "hf_space": cfg.hf_space}.get(
        cfg.ai_mode, cfg.vlm_model
    )
    revision = cfg.vlm_revision
    if cfg.ai_mode == "local":
        manifest = cfg.model_cache / "manifest.json"
        if manifest.is_file():
            try:
                versions = json.loads(manifest.read_text(encoding="utf-8"))
                revision = versions.get("vision", {}).get("revision", "unrecorded")
            except (OSError, ValueError):
                revision = "unrecorded"
    return cfg.ai_mode, name, revision


def enqueue(factory, cfg, session_id, request_id, sequence, captured, normalized, options=None):
    options = options or ScanOptions()
    if not isinstance(normalized, RedactedFrame):
        raise ValueError("Only a privacy-processed frame may enter persistent storage.")
    normalized = normalized.jpeg
    checksum = hashlib.sha256(normalized).hexdigest()
    path = None
    try:
        with LIFECYCLE_LOCK, factory.begin() as db:
            # Fixed lock order. This makes the global limit atomic across sessions.
            if not db.scalar(select(QueueControl).where(QueueControl.id == 1).with_for_update()):
                raise HTTPException(503, "Database needs initialization. Run scripts/init_db.py.")
            session = db.scalar(
                select(CaptureSession).where(CaptureSession.id == str(session_id)).with_for_update()
            )
            if not session:
                raise HTTPException(404, "Session not found. Reconnect the app.")
            require_allowed(db, session_id, capture=True, cloud=cfg.ai_mode in ("hf_space", "remote"))
            previous = db.scalar(
                select(Analysis).where(
                    Analysis.session_id == str(session_id), Analysis.request_id == str(request_id)
                )
            )
            if previous:
                if (
                    previous.image_sha256 != checksum
                    or previous.sequence != sequence
                    or ScanOptions.model_validate(previous.request_options or {}) != options
                ):
                    raise HTTPException(409, "Request ID belongs to a different capture.")
                return serialize(previous)
            if db.scalar(select(Analysis.id).where(Analysis.active_session_id == str(session_id))):
                raise HTTPException(409, "An analysis is already running for this session.")
            if (
                db.scalar(
                    select(func.count())
                    .select_from(Analysis)
                    .where(Analysis.status.in_(["queued", "running"]))
                )
                >= 8
            ):
                raise HTTPException(429, "The analysis queue is full. Try again later.")
            mode, model, revision = model_identity(cfg)
            row = Analysis(
                id=new_id(),
                session_id=str(session_id),
                request_id=str(request_id),
                active_session_id=str(session_id),
                sequence=sequence,
                captured_at=captured,
                image_sha256=checksum,
                mode=mode,
                model=model,
                revision=revision,
                image_path="",
                request_options=options.model_dump(),
                privacy_state="redacted",
                expires_at=utcnow() + timedelta(minutes=cfg.capture_retention_minutes),
            )
            row.image_path = row.id + ".jpg"
            path = cfg.media_dir / row.image_path
            path.write_bytes(normalized)
            db.add(row)
            db.flush()
            value = serialize(row)
        return value
    except BaseException:
        # If the database commit fails, do not retain an untracked capture.
        if path is not None:
            path.unlink(missing_ok=True)
        raise


def question_source(factory, cfg, identifier, *, include_ocr=False):
    with LIFECYCLE_LOCK, factory() as db:
        row = db.get(Analysis, str(identifier))
        if not row:
            raise HTTPException(404, "Capture not found or expired.")
        require_allowed(db, row.session_id, cloud=cfg.ai_mode in ("hf_space", "remote"))
        if row.privacy_state != "redacted" or (row.expires_at and row.expires_at <= utcnow()):
            raise HTTPException(404, "Capture is unavailable or expired.")
        if row.status != "completed":
            raise HTTPException(409, "Wait for this capture to finish.")
        if (row.mode, row.model, row.revision) != model_identity(cfg):
            raise HTTPException(409, "The AI configuration changed. Take a new capture before asking.")
        path = cfg.media_dir / row.image_path
        if not path.is_file():
            raise HTTPException(404, "This captured image expired.")
        if include_ocr:
            return {"path": path, "sha256": row.image_sha256, "expires_at": row.expires_at,
                    "pipeline_revision": (row.result or {}).get("pipeline_revision"),
                    "evidence": (row.result or {}).get("ocr_evidence"),
                    "ocr_profile": (row.result or {}).get("ocr_profile", "latin"),
                    "text_translations": (row.result or {}).get("text_translations", [])}
        return path, row.mode, iso(row.captured_at)


def save_answer(factory, identifier, text, answer, mode, captured_at, language="en"):
    try:
        with LIFECYCLE_LOCK, factory.begin() as db:
            # Lock against concurrent deletion while inserting the question.
            source = db.scalar(select(Analysis).where(Analysis.id == str(identifier)).with_for_update())
            if not source:
                raise HTTPException(404, "Capture deleted while answering.")
            require_allowed(db, source.session_id)
            if source.privacy_state != "redacted" or not source.expires_at or source.expires_at <= utcnow():
                raise HTTPException(404, "Capture expired while answering.")
            result = _record_answer(db, source, text, answer, language) | {"mode": mode}
        return result
    except IntegrityError:
        raise HTTPException(404, "Capture deleted while answering.") from None


def _record_answer(db, source, text, answer, language):
    question = Question(
        session_id=source.session_id, analysis_id=source.id,
        question=text, answer=answer, language=language,
        outcome="answered", expires_at=source.expires_at,
    )
    db.add(question)
    db.flush()
    return serialize_question(question, source)


def save_photo_answer(factory, cfg, session_id, photo, captured_at, question, answer, lines, language):
    if not isinstance(photo, RedactedFrame):
        raise ValueError("Only a privacy-processed photo may be saved.")
    identifier = new_id()
    mode, model, revision = model_identity(cfg)
    options = ScanOptions(mode="read", language=language).model_dump()
    description = "Photo taken for this text question." if language == "en" else "Photo prise pour cette question sur le texte."
    result = SceneResult(description=description, readable_text=lines).model_dump() | {"scan_options": options}
    path = None
    try:
        with LIFECYCLE_LOCK, factory.begin() as db:
            require_allowed(db, session_id, capture=True)
            now = utcnow()
            expires_at = captured_at + timedelta(minutes=cfg.capture_retention_minutes)
            if expires_at <= now:
                raise HTTPException(404, "Capture expired while answering.")
            source = Analysis(
                id=identifier, session_id=str(session_id), request_id=new_id(), sequence=0,
                captured_at=captured_at, completed_at=now, status="completed",
                mode=mode, model=model, revision=revision, result=result,
                image_path=identifier + ".jpg", image_sha256=hashlib.sha256(photo.jpeg).hexdigest(),
                privacy_state="redacted", request_options=options, search_text=" ".join(lines),
                expires_at=expires_at,
            )
            path = cfg.media_dir / source.image_path
            path.write_bytes(photo.jpeg)
            db.add(source)
            db.flush()
            response = _record_answer(db, source, question, answer, language) | {"mode": mode}
        return response
    except BaseException:
        if path is not None:
            path.unlink(missing_ok=True)
        raise


def serialize_question(question, source=None):
    return {
        "id": question.id,
        "session_id": question.session_id,
        "analysis_id": question.analysis_id,
        "question": question.question,
        "answer": question.answer,
        "language": question.language,
        "outcome": question.outcome,
        "created_at": iso(question.created_at),
        "expires_at": iso(question.expires_at),
        "captured_at": iso(source.captured_at) if source else None,
        "sources": [{"id": source.id, "captured_at": iso(source.captured_at)}] if source else [],
    }


def save_no_evidence_answer(factory, cfg, session_id, text, language, *, selection=False):
    answers = {
        "en": "I could not find a relevant recent image. I cannot answer confidently.",
        "fr": "Je ne trouve pas d’image récente pertinente. Je ne peux pas répondre avec certitude.",
        "ar": "لم أجد صورة حديثة ذات صلة. لا أستطيع الإجابة بثقة.",
    }
    if selection:
        answers = {
            "en": "Several recent frames could match. Choose a frame from Memory or the suggested matches, then ask again.",
            "fr": "Plusieurs images récentes peuvent correspondre. Choisissez une image dans la mémoire ou les propositions, puis posez à nouveau votre question.",
            "ar": "قد تتطابق عدة صور حديثة. اختر صورة ثم أعد طرح السؤال.",
        }
    with LIFECYCLE_LOCK, factory.begin() as db:
        # Recheck after retrieval so a revoked session cannot acquire new history.
        require_allowed(db, session_id)
        now = utcnow()
        question = Question(
            session_id=str(session_id), analysis_id=None, question=text.strip(),
            answer=answers[language], language=language, outcome="needs_selection" if selection else "no_evidence",
            created_at=now, expires_at=now + timedelta(minutes=cfg.capture_retention_minutes),
        )
        db.add(question)
        db.flush()
        result = serialize_question(question) | {"mode": cfg.ai_mode}
    return result


def speech_text(factory, body, actor=LEGACY_ACTOR):
    """Compatibility helper for callers that only need the validated text."""
    return speech_payload(factory, body, actor)["text"]


def speech_payload(factory, body, actor=LEGACY_ACTOR):
    with LIFECYCLE_LOCK, factory() as db:
        if body.analysis_id:
            row = db.get(Analysis, str(body.analysis_id))
            if not row:
                raise HTTPException(404, "Capture not found or expired.")
            session_access(db, row.session_id, actor, shared=True)
            require_allowed(db, row.session_id)
            if row.privacy_state != "redacted" or not row.expires_at or row.expires_at <= utcnow():
                raise HTTPException(404, "Capture expired or unavailable.")
            if not row.result:
                raise HTTPException(409, "No description is available yet.")
            return {"text": scene_speech(row.result, body.style, body.exclude_fingerprints),
                    "language": body.language, "expires_at": iso(row.expires_at)}
        question = db.get(Question, str(body.question_id))
        if not question or question.expires_at <= utcnow():
            raise HTTPException(404, "Answer not found or expired.")
        session_access(db, question.session_id, actor, shared=True)
        require_allowed(db, question.session_id)
        if question.analysis_id is None:
            return {"text": question.answer, "language": question.language or body.language,
                    "expires_at": iso(question.expires_at)}
        source = db.get(Analysis, question.analysis_id)
        if (
            not source or source.session_id != question.session_id
            or source.privacy_state != "redacted" or not source.expires_at
            or source.expires_at <= utcnow()
        ):
            raise HTTPException(404, "Source expired.")
        prefix = {
            "en": "Answer about the selected recorded image. ",
            "fr": "Réponse concernant l’image enregistrée sélectionnée. ",
            "ar": "إجابة عن الصورة المسجلة المحددة. ",
        }[question.language or body.language]
        return {"text": prefix + question.answer, "language": question.language or body.language,
                "expires_at": iso(min(question.expires_at, source.expires_at))}
