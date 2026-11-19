import asyncio
import base64
import contextlib
import hashlib
import hmac
import io
import wave
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from functools import partial
from pathlib import Path
from time import time
from typing import Literal
from uuid import UUID

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from sqlalchemy import and_, create_engine, event, or_, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker

from .accounts import AccountAuth, check_session, session_access, session_scope
from .answer_policy import MESSAGES, question_intent, refers_to_past_photo
from .assistance import question_guard
from .audit import AuditLog
from .cloud_budget import CloudBudget
from .azure_read import (
    AZURE_QUESTION_CONSENT_VERSION,
    AZURE_READ_CONSENT_VERSION,
    AZURE_SIGN_CONSENT_VERSION,
    AzureReadError,
    read_frame,
)
from .azure_read import MAX_IMAGE_BYTES as AZURE_MAX_BYTES
from .azure_vision import AZURE_VISION_CONSENT_VERSION, AzureVisionError, describe_frame
from .chirp_voice import ChirpVoice
from .config import Settings
from .consent import (
    CONSENT_TEXT,
    CONSENT_VERSION,
    LIFECYCLE_LOCK,
    LOCAL_CONSENT_TEXT,
    check_allowed,
    require_allowed,
    revoke,
)
from .deletion import queue_deletion, retry_deletions
from .image_processing import sign_retry_hint
from .media import MAX_AUDIO_BYTES, MAX_IMAGE_BYTES, normalize_audio, normalize_image
from .memory import needs_selection, retrieve
from .middleware import RequestMiddleware
from .models import Account, AccountLogin, Analysis, CaptureSession, NoticeReference, Question, utcnow
from .object_detection import target_class
from .notices import NoticeRequest, list_notices, update_notice
from .privacy import FaceRedactor, PrivacyError
from .providers import InferenceProvider, ProviderError
from .repository import (
    enqueue,
    question_source,
    save_answer,
    save_no_evidence_answer,
    save_photo_answer,
    serialize,
    serialize_question,
    speech_payload,
    speech_text,
)
from .schema_upgrade import initialize_schema
from .schemas import (
    AzureImageRequest,
    ConsentRequest,
    Language,
    QuestionRequest,
    SaveRequest,
    ScanOptions,
    SpeechRequest,
    WebRTCOffer,
    iso,
)
from .sign_voice import piper_audio
from .streaming import StreamHub
from .worker import run_cleanup, run_worker


def create_app(settings=None, *, start_worker=True, start_cleanup=True, provider=None, redactor=None):
    cfg = settings or Settings()
    database_url = cfg.database_url.get_secret_value()
    engine = create_engine(
        database_url,
        pool_pre_ping=True,
        connect_args={"check_same_thread": False, "timeout": 30}
        if database_url.startswith("sqlite:")
        else {},
    )
    if database_url.startswith("sqlite:"):

        @event.listens_for(engine, "connect")
        def sqlite_foreign_keys(connection, record):
            connection.execute("PRAGMA foreign_keys=ON")

    factory = sessionmaker(engine, expire_on_commit=False)
    inference = provider or InferenceProvider(cfg)
    protector = redactor or FaceRedactor(cfg.model_cache)
    accounts = AccountAuth(factory) if cfg.auth_mode == "accounts" else None
    signup_enabled = accounts is not None and cfg.allow_account_signup
    hub = StreamHub(factory, cfg, protector, accounts=accounts)

    audit = AuditLog(cfg.audit_dir)
    budget = CloudBudget(cfg)
    chirp_voice = ChirpVoice(
        cfg.chirp_project_id, cfg.chirp_credentials_file, cfg.chirp_speaker,
        cfg.audit_dir / "chirp-usage.sqlite3", cfg.chirp_monthly_limit,
    ) if cfg.chirp_project_id and cfg.chirp_monthly_limit else None
    local_models = getattr(inference, "local", None)
    local_read_enabled = cfg.ai_mode == "local" and local_models is not None
    azure_enabled = local_read_enabled and bool(cfg.azure_read_endpoint)
    vision_enabled = cfg.ai_mode == "local" and bool(cfg.azure_vision_endpoint) and local_models is not None
    consent_text = LOCAL_CONSENT_TEXT if cfg.ai_mode == "local" else CONSENT_TEXT
    if local_models:
        local_models.telemetry.observer = audit.event

    @asynccontextmanager
    async def lifespan(app):
        cfg.media_dir.mkdir(parents=True, exist_ok=True)
        if cfg.auto_initialize:
            await asyncio.to_thread(initialize_schema, engine)

        def verify_database():
            try:
                with engine.connect() as connection:
                    connection.execute(select(CaptureSession.owner_id, CaptureSession.admin_view_allowed).limit(1))
                    connection.execute(select(Question).limit(1))
                    connection.execute(select(NoticeReference).limit(1))
                    if accounts:
                        connection.execute(select(AccountLogin).limit(1))
                        connection.execute(select(Account).limit(1))
            except SQLAlchemyError as exc:
                raise RuntimeError(
                    "Database needs initialization or upgrade. Run scripts/init_db.py before starting v0.8.2."
                ) from exc

        await asyncio.to_thread(verify_database)
        task = asyncio.create_task(run_worker(factory, cfg, inference, audit)) if start_worker else None
        retention = asyncio.create_task(run_cleanup(factory, cfg, audit)) if start_cleanup else None
        try:
            yield
        finally:
            budget.forget()
            await hub.close()
            # Stop both loops before closing the database or audit writer.
            if task:
                task.cancel()
            if retention:
                retention.cancel()
            if retention:
                with contextlib.suppress(asyncio.CancelledError):
                    await retention
            if task:
                with contextlib.suppress(asyncio.CancelledError):
                    await task
            await inference.close()
            if chirp_voice:
                with contextlib.suppress(Exception):
                    await chirp_voice.close()
            await asyncio.to_thread(engine.dispose)
            audit.close()

    app = FastAPI(title="AI That Describes the World", version="0.8.2", lifespan=lifespan)
    app.add_middleware(
        RequestMiddleware, token=cfg.app_token.get_secret_value() if not accounts else "", audit=audit, accounts=accounts,
    )
    app.state.audit = audit
    app.state.factory, app.state.engine = factory, engine
    app.state.settings, app.state.provider = cfg, inference
    app.state.hub, app.state.redactor = hub, protector
    security = HTTPBearer(auto_error=False)
    interactive_lock = asyncio.Lock()

    def authorize(request: Request, credentials: HTTPAuthorizationCredentials | None = Depends(security)):
        actor = getattr(request.state, "actor", None)
        if actor is None or credentials is None:
            raise HTTPException(401, "Sign in to WorldLens.", headers={"WWW-Authenticate": "Bearer"})
        return actor

    def get_db():
        with factory() as db:
            yield db

    auth = [Depends(authorize)]

    def find(db, identifier, actor, *, shared=False):
        row = db.get(Analysis, str(identifier))
        if not row:
            raise HTTPException(404, "Capture not found or expired.")
        session_access(db, row.session_id, actor, shared=shared)
        require_allowed(db, row.session_id)
        if row.privacy_state != "redacted" or (row.expires_at and row.expires_at <= utcnow()):
            raise HTTPException(404, "Capture expired or not privacy-processed.")
        return row

    @app.exception_handler(ProviderError)
    async def provider_error(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=503)

    @app.exception_handler(PrivacyError)
    async def privacy_error(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=503)

    web_root = Path(__file__).resolve().parents[1] / "web"
    app.mount("/static", StaticFiles(directory=web_root, check_dir=False), name="static")

    @app.get("/")
    @app.get("/app")
    @app.get("/dashboard")
    def web_client(request: Request):
        return FileResponse(
            web_root / ("index.html" if request.url.path == "/dashboard" else "mobile.html"),
            headers={
                "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' blob: data:; media-src 'self' blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'",
                "Permissions-Policy": "camera=(self), microphone=(self)",
            },
        )

    @app.get("/health")
    def health(db=Depends(get_db)):
        try:
            db.execute(text("SELECT 1"))
            return {"status": "ok", "version": "0.8.0"}
        except Exception:
            raise HTTPException(503, "Database unavailable.") from None

    @app.get("/auth/mode")
    def auth_mode():
        return {"mode": cfg.auth_mode, **({"signup_enabled": True} if signup_enabled else {})}

    async def credentials(request):
        try:
            data = await request.json()
        except (UnicodeError, ValueError):
            raise HTTPException(422, "Enter a username and password.") from None
        if not isinstance(data, dict):
            raise HTTPException(422, "Enter a username and password.")
        return data

    @app.post("/auth/register", status_code=201)
    async def register(request: Request):
        if not signup_enabled:
            raise HTTPException(404, "Account creation is disabled.")
        data = await credentials(request)
        if data.keys() != {"username", "password"}:
            raise HTTPException(422, "Enter a username and password.")
        username = await asyncio.to_thread(
            accounts.register, data["username"], data["password"], request.client.host if request.client else "",
        )
        return {"username": username}

    @app.post("/auth/login")
    async def login(request: Request):
        if accounts is None:
            raise HTTPException(404, "Account sign-in is disabled.")
        data = await credentials(request)
        token, account, expiry = await asyncio.to_thread(
            accounts.login, data.get("username"), data.get("password"),
            request.client.host if request.client else "",
        )
        return {"access_token": token, "username": account.username, "role": account.role, "expires_at": iso(expiry)}

    @app.post("/auth/logout", status_code=204, dependencies=auth)
    async def logout(actor=Depends(authorize)):
        if accounts is None:
            raise HTTPException(404, "Account sign-in is disabled.")
        await asyncio.to_thread(accounts.logout, actor)
        await hub.close_login(actor.login_id)
        return Response(status_code=204)

    @app.get("/auth/users", dependencies=auth)
    def list_users(actor=Depends(authorize), db=Depends(get_db)):
        if actor.role != "admin":
            raise HTTPException(403, "Administrator access required.")
        rows = db.scalars(select(Account).order_by(Account.username).limit(100))
        return {"items": [{"username": row.username, "role": row.role} for row in rows]}

    @app.get("/status", dependencies=auth)
    def status():
        return {
            "mode": cfg.ai_mode,
            "model": cfg.local_vision_model
            if cfg.ai_mode in ("local", "hf_space")
            else cfg.vlm_model
            if cfg.ai_mode == "remote"
            else "synthetic-demo",
            "voice_input": cfg.ai_mode in ("local", "hf_space") or bool(cfg.stt_base_url and cfg.stt_model),
            "voice_output": True,
            "speech_output": "device",
            "piper_answers": bool(cfg.piper_sign_dir),
            "chirp_voice": chirp_voice is not None,
            "notice_comparison": True,
            "temporary_retention_hours": cfg.temp_retention_hours,
            "semantic_search": cfg.ai_mode in ("local", "hf_space"),
            "schema_version": 5,
            "languages": ["en", "fr"] if cfg.ai_mode in ("local", "hf_space") else ["en", "ar", "fr"],
            "scan_modes": ["describe", "read", "find"],
            "webrtc": True,
            "webrtc_turn": bool(cfg.webrtc_turn_host),
            "consent_required": True,
            "cloud_processing": cfg.ai_mode in ("hf_space", "remote"),
            "consent_text": consent_text,
            "consent_version": CONSENT_VERSION,
            "azure_read_consent_version": AZURE_READ_CONSENT_VERSION if azure_enabled else None,
            "azure_sign_consent_version": AZURE_SIGN_CONSENT_VERSION if azure_enabled else None,
            "azure_question_consent_version": AZURE_QUESTION_CONSENT_VERSION if azure_enabled else None,
            "sign_consent_version": AZURE_SIGN_CONSENT_VERSION if local_read_enabled else None,
            "azure_vision_consent_version": AZURE_VISION_CONSENT_VERSION if vision_enabled else None,
            "retention_minutes": cfg.capture_retention_minutes,
            "privacy_ready": (cfg.model_cache / "face_detection_yunet.onnx").is_file(),
            "arabic_text_enabled": bool(local_models and cfg.arabic_text_enabled),
            "object_detection_enabled": bool(local_models and cfg.object_detection_enabled),
            "depth_target_matching": bool(local_read_enabled and cfg.object_detection_enabled and
                                          (cfg.model_cache / "object_detection_yolox_2022nov.onnx").is_file()),
            "object_model_available": (cfg.model_cache / 'object_detection_yolox_2022nov.onnx').is_file(),
            "image_enhancement_enabled": bool(local_models and cfg.image_enhancement_enabled),
            "inference": {
                "busy": local_models.gate.active,
                "waiting": len(local_models.gate.waiters),
                "stages": local_models.telemetry.snapshot(),
            } if local_models else None,
        }

    @app.get("/admin/cloud-usage", dependencies=auth)
    def cloud_usage(actor=Depends(authorize)):
        if actor.role not in ("admin", "legacy"):
            raise HTTPException(403, "Administrator access required.")
        return budget.summary()

    @app.post("/sessions", status_code=201, dependencies=auth)
    def create_session(actor=Depends(authorize), db=Depends(get_db)):
        row = CaptureSession(owner_id=actor.user_id)
        db.add(row)
        db.commit()
        return {
            "id": row.id,
            "consent": row.consent,
            "consent_text": consent_text,
            "consent_version": CONSENT_VERSION,
        }

    @app.get("/sessions", dependencies=auth)
    def list_sessions(actor=Depends(authorize), db=Depends(get_db)):
        rows = db.execute(
            select(CaptureSession, Account.username)
            .outerjoin(Account, Account.id == CaptureSession.owner_id)
            .where(CaptureSession.consent == "allowed", session_scope(actor, shared=True))
            .order_by(CaptureSession.created_at.desc())
            .limit(30)
        )
        return {
            "items": [
                {
                    "id": r.id,
                    "created_at": iso(r.created_at),
                    "stopped_at": iso(r.stopped_at),
                    **({"owner": owner} if owner is not None else {}),
                    **hub.status(r.id),
                }
                for r, owner in rows
            ]
        }

    @app.get("/sessions/{identifier}", dependencies=auth)
    def get_session(identifier: UUID, actor=Depends(authorize), db=Depends(get_db)):
        row = session_access(db, identifier, actor, shared=True)
        return {
            "id": row.id,
            "consent": row.consent,
            "cloud_allowed": row.cloud_allowed,
            "can_manage": row.owner_id == actor.user_id,
            "stopped_at": iso(row.stopped_at),
            **hub.status(identifier),
        }

    async def erase_session(identifier, actor):
        await asyncio.to_thread(check_session, factory, identifier, actor)
        bus = hub.sessions.get(str(identifier))
        if bus:
            bus.closed = True
        value = await asyncio.to_thread(revoke, factory, cfg, identifier)
        budget.forget(identifier)
        await hub.stop(identifier)
        return value

    @app.post("/sessions/{identifier}/consent", dependencies=auth)
    async def consent(identifier: UUID, body: ConsentRequest, actor=Depends(authorize)):
        if body.decision == "deny":
            return await erase_session(identifier, actor)
        if body.version in (AZURE_READ_CONSENT_VERSION, AZURE_QUESTION_CONSENT_VERSION) and not (
            azure_enabled and body.cloud_allowed
        ):
            raise HTTPException(422, "Azure Read consent requires the configured Azure reading option.")
        if body.version == AZURE_SIGN_CONSENT_VERSION and not (
            local_read_enabled and (azure_enabled or not body.cloud_allowed)
        ):
            raise HTTPException(422, "The selected sign reading option is unavailable.")
        if body.version == AZURE_VISION_CONSENT_VERSION and not (vision_enabled and body.cloud_allowed):
            raise HTTPException(422, "Azure Vision consent requires the configured Azure description option.")

        def grant():
            with LIFECYCLE_LOCK, factory.begin() as db:
                row = session_access(db, identifier, actor)
                if row.consent != "pending":
                    raise HTTPException(409, "Consent has already been decided. Create a new session.")
                row.consent, row.consent_at = "allowed", utcnow()
                row.cloud_allowed = body.cloud_allowed
                row.consent_version = body.version
                row.admin_view_allowed = actor.user_id is not None and body.admin_view_allowed
            return {"id": str(identifier), "consent": "allowed", "cloud_allowed": body.cloud_allowed}

        return await asyncio.to_thread(grant)

    @app.delete("/sessions/{identifier}", dependencies=auth)
    async def delete_session(identifier: UUID, actor=Depends(authorize)):
        return await erase_session(identifier, actor)

    @app.post("/sessions/{identifier}/stop", dependencies=auth)
    async def stop_session(identifier: UUID, actor=Depends(authorize)):
        def mark_stopped():
            with LIFECYCLE_LOCK, factory.begin() as db:
                session_access(db, identifier, actor)
                row = require_allowed(db, identifier)
                row.stopped_at = utcnow()

        await asyncio.to_thread(mark_stopped)
        budget.forget(identifier)
        await hub.stop(identifier)
        return {"stopped": True}

    @app.post("/sessions/{identifier}/webrtc", dependencies=auth)
    async def webrtc(identifier: UUID, body: WebRTCOffer, actor=Depends(authorize)):
        await asyncio.to_thread(check_session, factory, identifier, actor, shared=body.role == "viewer")
        return await hub.offer(identifier, body, actor=actor)

    @app.post("/sessions/{identifier}/depth-target", dependencies=auth)
    async def depth_target(identifier: UUID, images: list[UploadFile] = File(),
                           target: str = Form(max_length=80), rotation: int = Form(), actor=Depends(authorize)):
        if not local_read_enabled or not cfg.object_detection_enabled:
            raise HTTPException(503, "Object matching is unavailable.")
        label = target_class(target)
        if not label or rotation not in (0, 90, 180, 270) or len(images) != 3:
            raise HTTPException(422, "Choose a supported object such as a chair or backpack.")
        if interactive_lock.locked():
            raise HTTPException(429, "Image processing is busy. Try again.")

        def permitted():
            with LIFECYCLE_LOCK, factory() as db:
                session_access(db, identifier, actor)
                row = require_allowed(db, identifier, capture=True)
                if row.consent_version != CONSENT_VERSION or row.cloud_allowed:
                    raise HTTPException(403, "Start a local-only measurement with permission.")

        async with interactive_lock:
            await asyncio.to_thread(permitted)
            boxes = []
            for upload in images:
                data = await upload.read(1_000_001)
                if len(data) > 1_000_000:
                    raise HTTPException(413, "The camera frame is too large.")
                try:
                    normalized = await asyncio.to_thread(normalize_image, data, rotation)
                except ValueError as exc:
                    raise HTTPException(422, str(exc)) from exc
                # Orient BEFORE redaction so the face detector receives an upright image.
                protected = await asyncio.to_thread(protector.apply, normalized)
                await asyncio.to_thread(permitted)
                box = await local_models.run(local_models.unique_target_box, protected.jpeg, label, priority=0)
                if box is None:
                    await asyncio.to_thread(permitted)
                    return {"boxes": []}
                boxes.append(box)
            await asyncio.to_thread(permitted)
            return {"boxes": boxes}

    @app.get("/sessions/{identifier}/ice", dependencies=auth)
    def stream_ice(identifier: UUID, actor=Depends(authorize), db=Depends(get_db)):
        session_access(db, identifier, actor, shared=True)
        require_allowed(db, identifier, capture=True)
        if not cfg.webrtc_turn_host:
            return {"iceServers": []}
        # coturn's REST authentication requires an expiry and an HMAC-SHA1 credential.
        username = f"{int(time()) + 3600}:{actor.user_id or 'legacy'}"
        secret = cfg.webrtc_turn_secret.get_secret_value().encode("ascii")
        credential = base64.b64encode(hmac.digest(secret, username.encode("ascii"), "sha1")).decode("ascii")
        return {"iceServers": [{
            "urls": f"turn:{cfg.webrtc_turn_host}:3478?transport=tcp",
            "username": username,
            "credential": credential,
        }], "iceTransportPolicy": "relay"}

    @app.post("/analyses", status_code=202, dependencies=auth)
    async def submit(
        session_id: UUID = Form(),
        request_id: UUID = Form(),
        sequence: int = Form(ge=0),
        captured_at: datetime = Form(),
        image: UploadFile = File(),
        language: Language = Form("en"),
        scan_mode: str = Form("describe"),
        target: str = Form("", max_length=80),
        traffic_signals: bool = Form(False),
        actor=Depends(authorize),
    ):
        await asyncio.to_thread(check_session, factory, session_id, actor)
        try:
            options = ScanOptions(
                language=language, mode=scan_mode, target=target, traffic_signals=traffic_signals
            )
        except ValidationError:
            raise HTTPException(422, "Choose Describe, Read, or Find; Find needs an object name.") from None
        if captured_at.tzinfo is None:
            raise HTTPException(422, "Capture time must include its timezone.")
        captured = captured_at.astimezone(timezone.utc).replace(tzinfo=None)
        if abs((utcnow() - captured).total_seconds()) > 300:
            raise HTTPException(422, "Capture is too old or the device clock is incorrect.")
        data = await image.read(MAX_IMAGE_BYTES + 1)
        await image.close()
        try:
            normalized = await asyncio.to_thread(normalize_image, data)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        await asyncio.to_thread(
            check_allowed, factory, session_id, capture=True, cloud=cfg.ai_mode in ("hf_space", "remote")
        )
        normalized = await asyncio.to_thread(protector.apply, normalized)
        value = await asyncio.to_thread(
            enqueue, factory, cfg, session_id, request_id, sequence, captured, normalized, options
        )
        audit.event("analysis_admitted", analysis_id=value["id"], outcome=value["status"])
        return value

    @app.get("/analyses/{identifier}", dependencies=auth)
    def get_analysis(identifier: UUID, actor=Depends(authorize), db=Depends(get_db)):
        return serialize(find(db, identifier, actor, shared=True))

    @app.get("/analyses/{identifier}/image", dependencies=auth)
    def get_image(identifier: UUID, actor=Depends(authorize), db=Depends(get_db)):
        path = cfg.media_dir / find(db, identifier, actor, shared=True).image_path
        if not path.is_file():
            raise HTTPException(404, "The captured image is no longer available.")
        try:
            return Response(path.read_bytes(), media_type="image/jpeg", headers={"Cache-Control": "no-store"})
        except OSError:
            raise HTTPException(404, "Image deleted or expired.") from None

    @app.patch("/analyses/{identifier}", dependencies=auth)
    def save(identifier: UUID, body: SaveRequest, actor=Depends(authorize), db=Depends(get_db)):
        row = db.scalar(select(Analysis).where(Analysis.id == str(identifier)).with_for_update())
        if not row:
            raise HTTPException(404, "Capture not found or expired.")
        find(db, identifier, actor)
        if row.status != "completed":
            raise HTTPException(409, "Only completed results can be saved.")
        row.saved = body.saved
        db.commit()
        return serialize(row)

    @app.get("/history", dependencies=auth)
    def history(
        q: str = "",
        limit: int = 30,
        offset: int = 0,
        session_id: UUID | None = None,
        recent: bool = False,
        actor=Depends(authorize),
        db=Depends(get_db),
    ):
        if len(q) > 200 or not 1 <= limit <= 100 or offset < 0:
            raise HTTPException(422, "Invalid search or pagination parameters.")
        query = (
            select(Analysis)
            .join(CaptureSession)
            .where(
                CaptureSession.consent == "allowed",
                session_scope(actor, shared=True),
                Analysis.privacy_state == "redacted",
                Analysis.expires_at > utcnow(),
            )
        )
        if not recent:
            query = query.where(Analysis.saved.is_(True))
        if session_id:
            session_access(db, session_id, actor, shared=True)
            require_allowed(db, session_id)
            query = query.where(Analysis.session_id == str(session_id))
        if q.strip():
            query = query.where(Analysis.search_text.contains(q.strip(), autoescape=True))
        rows = db.scalars(query.order_by(Analysis.created_at.desc(), Analysis.id).offset(offset).limit(limit))
        return {"items": [serialize(row) for row in rows], "limit": limit, "offset": offset}

    @app.delete("/analyses/{identifier}", status_code=204, dependencies=auth)
    def delete(identifier: UUID, actor=Depends(authorize), db=Depends(get_db)):
        row = db.scalar(select(Analysis).where(Analysis.id == str(identifier)).with_for_update())
        if not row:
            raise HTTPException(404, "Capture not found or expired.")
        session_access(db, row.session_id, actor)
        require_allowed(db, row.session_id)
        if row.status in ("queued", "running"):
            raise HTTPException(409, "Wait until analysis finishes before deleting it.")
        queue_deletion(db, row)
        db.delete(row)
        db.commit()
        with LIFECYCLE_LOCK:
            pending = retry_deletions(factory, cfg)
        if pending:
            audit.event("media_delete_pending", analysis_id=str(identifier), outcome="retry_on_cleanup")
        return Response(status_code=204)

    async def answer_source(path, identifier, question, language):
        if hasattr(inference, "answer_from_source"):
            return await inference.answer_from_source(
                path, question, language, partial(question_source, factory, cfg, identifier, include_ocr=True),
            )
        return await inference.answer(path, question, language)

    def read_snapshot(path, checksum, limit):
        try:
            with path.open("rb") as handle:
                image = handle.read(limit + 1)
        except OSError as exc:
            raise HTTPException(404, "The protected snapshot is unavailable.") from exc
        if len(image) > limit:
            raise HTTPException(413, "The protected snapshot exceeds the size limit.")
        if hashlib.sha256(image).hexdigest() != checksum:
            raise HTTPException(409, "The protected snapshot changed. Take a new snapshot.")
        return image

    def azure_snapshot(identifier, session_id, actor, scan_mode, consent_version):
        with LIFECYCLE_LOCK, factory() as db:
            session_access(db, session_id, actor)
            row = db.get(Analysis, str(identifier))
            if row is None or row.session_id != str(session_id):
                raise HTTPException(404, "Snapshot not found in this session.")
            require_allowed(db, session_id, capture=True, azure_version=consent_version)
            if (row.request_options or {}).get("mode") != scan_mode:
                raise HTTPException(409, f"Choose a {scan_mode.title()} image before using Azure.")
            if scan_mode == "read" and (utcnow() - row.captured_at).total_seconds() > 90:
                raise HTTPException(409, "Take a fresh Read snapshot before using Azure.")
            path, mode, captured_at = question_source(factory, cfg, identifier)
            image = read_snapshot(path, row.image_sha256, AZURE_MAX_BYTES)
            return image, path, mode, captured_at

    async def cloud_read(image, actor, scope):
        return await budget.submit("read", actor, scope, image, lambda: read_frame(
            cfg.azure_read_endpoint, cfg.azure_read_key.get_secret_value(), image), AzureReadError)

    async def read_protected_photo(image, allow_azure, actor, scope):
        if allow_azure:
            try:
                lines = await cloud_read(image, actor, scope)
                return lines, "azure"
            except AzureReadError:
                return await local_models.read_photo(image), "local_fallback"
        return await local_models.read_photo(image), "local"

    async def render_photo_reading(lines, language):
        return await local_models.render_reading(lines, language) if lines else MESSAGES[language]["no_text"]

    async def voice_audio(language, text_value, chirp):
        if chirp and chirp_voice:
            audio = await chirp_voice.audio(language, text_value)
            if audio:
                return audio
        if cfg.piper_sign_dir:
            return await piper_audio(cfg.piper_sign_dir, language, text_value)
        return None

    @app.get("/sessions/{identifier}/notices", dependencies=auth)
    def notices(identifier: UUID, actor=Depends(authorize), db=Depends(get_db)):
        with LIFECYCLE_LOCK:
            session_access(db, identifier, actor, shared=True)
            require_allowed(db, identifier)
            return JSONResponse({"items": list_notices(db, str(identifier), cfg.media_dir)},
                                headers={"Cache-Control": "no-store"})

    @app.post("/sessions/{identifier}/notices", dependencies=auth)
    async def notice(
        identifier: UUID, body: NoticeRequest, piper: bool = False, chirp: bool = False,
        actor=Depends(authorize),
    ):
        def save():
            with LIFECYCLE_LOCK, factory.begin() as db:
                # Serialize updates to a name across requests in the same session.
                db.scalar(select(CaptureSession).where(CaptureSession.id == str(identifier)).with_for_update())
                session_access(db, identifier, actor)
                require_allowed(db, identifier)
                return update_notice(db, str(identifier), body, cfg.media_dir)

        result = await asyncio.to_thread(save)
        wants_audio = (chirp and chirp_voice) or ((chirp or piper) and cfg.piper_sign_dir)
        if result["outcome"] in ("changed", "same") and wants_audio and not interactive_lock.locked():
            async with interactive_lock:
                audio = await voice_audio(result["language"], result["answer"], chirp)

            def recheck_photos():
                with LIFECYCLE_LOCK, factory() as db:
                    for source in (result["before"], result["after"]):
                        row = find(db, source["id"], actor)
                        if not (cfg.media_dir / row.image_path).is_file():
                            raise HTTPException(404, "A notice photo expired or was deleted.")

            await asyncio.to_thread(recheck_photos)
            if audio:
                result["audio_wav"] = audio
        return JSONResponse(result, headers={"Cache-Control": "no-store"})

    @app.post("/sessions/{identifier}/read-sign", dependencies=auth)
    async def read_sign(
        identifier: UUID, image: UploadFile = File(),
        voice_language: Literal["en", "fr"] | None = Form(None), chirp: bool = Form(False),
        actor=Depends(authorize),
    ):
        if not local_read_enabled:
            raise HTTPException(503, "Sign reading is unavailable.")
        if interactive_lock.locked():
            raise HTTPException(429, "Another voice or question request is running.")

        def check_read_permission():
            with LIFECYCLE_LOCK, factory() as db:
                session_access(db, identifier, actor)
                session = require_allowed(db, identifier, capture=True)
                if session.consent_version != AZURE_SIGN_CONSENT_VERSION:
                    raise HTTPException(403, "This session has no permission for sign reading.")
                return azure_enabled and session.cloud_allowed

        async with interactive_lock:
            await asyncio.to_thread(check_read_permission)
            data = await image.read(MAX_IMAGE_BYTES + 1)
            await image.close()
            try:
                normalized = await asyncio.to_thread(normalize_image, data)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
            protected = await asyncio.to_thread(protector.apply, normalized)
            allow_azure = await asyncio.to_thread(check_read_permission)
            lines, read_provider = await read_protected_photo(protected.jpeg, allow_azure, actor, identifier)
            await asyncio.to_thread(check_read_permission)
            expires_at = utcnow() + timedelta(minutes=cfg.capture_retention_minutes)
            text_value = "\n".join(lines)
            result = {"text": text_value, "expires_at": iso(expires_at), "read_provider": read_provider}
            if voice_language and not text_value:
                result["retry_hint"] = await asyncio.to_thread(sign_retry_hint, protected.jpeg, voice_language)
                await asyncio.to_thread(check_read_permission)
            if voice_language and text_value and (cfg.piper_sign_dir or (chirp and chirp_voice)):
                await asyncio.to_thread(check_read_permission)
                audio = await voice_audio(voice_language, text_value, chirp)
                if audio:
                    result["audio_wav"] = audio
                await asyncio.to_thread(check_read_permission)
            return JSONResponse(result, headers={"Cache-Control": "no-store"})

    @app.post("/analyses/{identifier}/azure-read", dependencies=auth)
    async def azure_read(identifier: UUID, body: AzureImageRequest, actor=Depends(authorize)):
        if not azure_enabled:
            raise HTTPException(503, "Azure Read is not configured on this laptop.")
        if interactive_lock.locked():
            raise HTTPException(429, "Another voice or question request is running.")
        async with interactive_lock, inference.interactive() if hasattr(inference, "interactive") else contextlib.nullcontext():
            image, path, mode, captured_at = await asyncio.to_thread(
                azure_snapshot, identifier, body.session_id, actor, "read", AZURE_READ_CONSENT_VERSION,
            )
            question = "Read the visible text in this frame." if body.language == "en" else "Lisez le texte visible dans cette image."
            try:
                lines = await cloud_read(image, actor, body.session_id)
                if not lines:
                    raise AzureReadError("Azure found no confident text.")
                answer = await local_models.render_reading(lines, body.language)
                provider_name = "azure"
            except (AzureReadError, ProviderError):
                answer = await answer_source(path, identifier, question, body.language)
                provider_name = "local_fallback"
            response = await asyncio.to_thread(
                save_answer, factory, identifier, question, answer, mode, captured_at, body.language,
            )
            return response | {"read_provider": provider_name}

    @app.post("/analyses/{identifier}/azure-describe", dependencies=auth)
    async def azure_describe(identifier: UUID, body: AzureImageRequest, actor=Depends(authorize)):
        if not vision_enabled:
            raise HTTPException(503, "Azure Vision is not configured on this laptop.")
        if interactive_lock.locked():
            raise HTTPException(429, "Another voice or question request is running.")
        async with interactive_lock:
            image, path, mode, captured_at = await asyncio.to_thread(
                azure_snapshot, identifier, body.session_id, actor, "describe", AZURE_VISION_CONSENT_VERSION,
            )
            question = "Describe this image." if body.language == "en" else "Décrivez cette image."
            try:
                caption, objects = await budget.submit("vision", actor, body.session_id, image, lambda: describe_frame(
                    cfg.azure_vision_endpoint, cfg.azure_vision_key.get_secret_value(), image), AzureVisionError)
            except AzureVisionError:
                answer = await answer_source(path, identifier, question, body.language)
                response = await asyncio.to_thread(
                    save_answer, factory, identifier, question, answer, mode, captured_at, body.language)
                return response | {"description_provider": "local_fallback"}
            answer = caption + (" Possible objects: " + ", ".join(objects) + "." if objects else "")
            if body.language == "fr":
                try:
                    answer = await local_models.run(local_models.translate, answer, "en", "fr", priority=0)
                except (OSError, ValueError) as exc:
                    raise HTTPException(503, "The laptop could not translate the Azure description.") from exc
                if not answer.strip():
                    raise HTTPException(503, "The laptop could not translate the Azure description.")
            response = await asyncio.to_thread(
                save_answer, factory, identifier, question, answer, mode, captured_at, body.language,
            )
            return response | {"description_provider": "azure"}

    def question_azure_allowed(session):
        return azure_enabled and session.cloud_allowed and session.consent_version == AZURE_QUESTION_CONSENT_VERSION

    def question_snapshot(identifier, actor, read_text):
        with LIFECYCLE_LOCK, factory() as db:
            row = find(db, identifier, actor)
            path, mode, captured_at = question_source(factory, cfg, identifier)
            session = db.get(CaptureSession, row.session_id)
            image = None
            if read_text and question_azure_allowed(session):
                image = read_snapshot(path, row.image_sha256, MAX_IMAGE_BYTES)
            return path, mode, captured_at, image, row.session_id

    def current_read_permission(session_id, actor):
        with LIFECYCLE_LOCK, factory() as db:
            session_access(db, session_id, actor)
            return question_azure_allowed(require_allowed(db, session_id, capture=True))

    async def read_current_question(session_id, actor, question, language):
        await asyncio.to_thread(current_read_permission, session_id, actor)
        photo, captured_at = await hub.capture_photo(session_id)
        allow_azure = await asyncio.to_thread(current_read_permission, session_id, actor)
        lines, read_provider = await read_protected_photo(photo.jpeg, allow_azure, actor, session_id)
        answer = await render_photo_reading(lines, language)
        response = await asyncio.to_thread(
            save_photo_answer, factory, cfg, session_id, photo, captured_at, question, answer, lines, language,
        )
        return response | {"read_provider": read_provider, "can_retake": not lines}

    @app.post("/questions", dependencies=auth)
    async def ask(body: QuestionRequest, actor=Depends(authorize)):
        question = body.question.strip()
        if not question:
            raise HTTPException(422, "Enter a question.")
        if interactive_lock.locked():
            raise HTTPException(429, "Another voice or question request is running.")
        async with interactive_lock, inference.interactive() if hasattr(inference, "interactive") else contextlib.nullcontext():
            identifier = body.analysis_id
            intent = question_intent(question, "")
            read_text = (
                local_read_enabled and body.language in ("en", "fr") and intent.kind == "read"
                and intent.word_count is None and not intent.no_brand and not question_guard(question)
            )
            if body.session_id:
                await asyncio.to_thread(check_session, factory, body.session_id, actor)
                await asyncio.to_thread(check_allowed, factory, body.session_id)
                if read_text and not refers_to_past_photo(question) and (
                    body.live_camera or hub.status(body.session_id)["streaming"]
                ):
                    return await read_current_question(body.session_id, actor, question, body.language)
                if hasattr(inference, "retrieval_query"):
                    vector, translated = await inference.retrieval_query(body.question, body.language)
                else:
                    vector = await inference.embed_text(body.question, body.language) if hasattr(inference, "embed_text") else None
                    translated = None
                with local_models.telemetry.measure("retrieval") if local_models else contextlib.nullcontext():
                    candidates = await asyncio.to_thread(
                        retrieve, factory, body.session_id, body.question, vector, cfg.clip_model,
                        body.recent_seconds, alternate_query=translated,
                    )
                if not candidates:
                    return await asyncio.to_thread(
                        save_no_evidence_answer, factory, cfg, body.session_id,
                        body.question, body.language,
                    )
                if needs_selection(candidates):
                    response = await asyncio.to_thread(
                        save_no_evidence_answer, factory, cfg, body.session_id,
                        body.question, body.language, selection=True,
                    )
                    response["candidates"] = [{key: candidate[key] for key in ("id", "captured_at", "expires_at")}
                                               | {"description": (candidate.get("result") or {}).get("description", "")[:240]}
                                               for candidate in candidates]
                    return response
                identifier = candidates[0]["id"]
            path, mode, captured_at, image, source_session = await asyncio.to_thread(question_snapshot, identifier, actor, read_text)
            read_provider = None
            if image is not None:
                lines, read_provider = await read_protected_photo(image, True, actor, source_session)
                answer = await render_photo_reading(lines, body.language)
            else:
                answer = await answer_source(path, identifier, question, body.language)
            response = await asyncio.to_thread(
                save_answer,
                factory,
                identifier,
                question,
                answer,
                mode,
                captured_at,
                body.language,
            )
            return response | {"read_provider": read_provider} if read_provider else response

    @app.get("/sessions/{identifier}/questions", dependencies=auth)
    def session_questions(identifier: UUID, actor=Depends(authorize), db=Depends(get_db)):
        with LIFECYCLE_LOCK:
            session_access(db, identifier, actor, shared=True)
            require_allowed(db, identifier)
            now = utcnow()
            rows = db.execute(
                select(Question, Analysis)
                .outerjoin(Analysis, Question.analysis_id == Analysis.id)
                .where(
                    Question.session_id == str(identifier), Question.expires_at > now,
                    or_(Question.analysis_id.is_(None), and_(
                        Analysis.session_id == Question.session_id,
                        Analysis.privacy_state == "redacted", Analysis.expires_at > now,
                    )),
                )
                .order_by(Question.created_at.desc(), Question.id)
                .limit(50)
            )
            return {"items": [serialize_question(question, source) for question, source in rows]}

    @app.post("/speech-text", dependencies=auth)
    async def spoken_text(body: SpeechRequest, piper: bool = False, chirp: bool = False, actor=Depends(authorize)):
        if bool(body.analysis_id) == bool(body.question_id):
            raise HTTPException(422, "Supply one analysis_id or question_id.")
        result = await asyncio.to_thread(speech_payload, factory, body, actor)
        wants_audio = (chirp and chirp_voice) or ((piper or chirp) and cfg.piper_sign_dir)
        if wants_audio and not interactive_lock.locked():
            async with interactive_lock:
                audio = await voice_audio(result["language"], result["text"], chirp)
                refreshed = await asyncio.to_thread(speech_payload, factory, body, actor)
                if audio and refreshed["text"] == result["text"] and refreshed["language"] == result["language"]:
                    refreshed["audio_wav"] = audio
                return refreshed
        return result

    @app.post("/transcriptions", dependencies=auth)
    async def transcribe(
        audio: UploadFile = File(), language: Language = Form("en"), session_id: UUID = Form(),
        actor=Depends(authorize),
    ):
        await asyncio.to_thread(check_session, factory, session_id, actor)
        data = await audio.read(MAX_AUDIO_BYTES + 1)
        await audio.close()
        if len(data) > MAX_AUDIO_BYTES:
            raise HTTPException(413, "Recording exceeds 4 MB.")
        await asyncio.to_thread(
            check_allowed, factory, session_id, cloud=bool(cfg.stt_base_url and cfg.ai_mode == "remote")
        )
        if data[:4] != b"RIFF":
            try:
                data = await asyncio.to_thread(normalize_audio, data)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
        try:
            with wave.open(io.BytesIO(data), "rb") as wav:
                if (
                    not 0 < wav.getnframes() / wav.getframerate() <= 31
                    or wav.getnchannels() != 1
                    or wav.getsampwidth() != 2
                    or wav.getframerate() != 16000
                    or wav.getcomptype() != "NONE"
                    or len(wav.readframes(wav.getnframes())) != wav.getnframes() * 2
                ):
                    raise ValueError()
        except (wave.Error, EOFError, ValueError, ZeroDivisionError):
            raise HTTPException(422, "Use mono 16 kHz, 16-bit WAV, up to 30 seconds.") from None
        if interactive_lock.locked():
            raise HTTPException(429, "Another voice or question request is running.")
        async with interactive_lock, inference.interactive() if hasattr(inference, "interactive") else contextlib.nullcontext():
            transcript = await inference.transcribe(data, language)
            await asyncio.to_thread(check_allowed, factory, session_id)
            return {"text": transcript}

    @app.post("/speech", dependencies=auth)
    async def speech(body: SpeechRequest, actor=Depends(authorize)):
        if bool(body.analysis_id) == bool(body.question_id):
            raise HTTPException(422, "Supply exactly one analysis_id or question_id.")
        if interactive_lock.locked():
            raise HTTPException(429, "Another voice or question request is running.")
        async with interactive_lock:
            value = await asyncio.to_thread(speech_text, factory, body, actor)
            return Response(
                await inference.speak(value, body.language),
                media_type="audio/mpeg",
                headers={"Cache-Control": "no-store"},
            )

    return app
