"""One bounded AI worker. Blocking model and file operations run in threads."""

import asyncio
import contextlib
import logging
import time
from datetime import timedelta

from sqlalchemy import delete, or_, select

from .assistance import enrich_scene, restriction_alerts  # noqa: F401
from .consent import LIFECYCLE_LOCK, require_allowed
from .deletion import queue_deletion, retry_deletions
from .models import Analysis, Question, utcnow
from .providers import ProviderError
from .repository import model_identity
from .schemas import ScanOptions

logger = logging.getLogger(__name__)


def scan_options(factory, job_id):
    with factory() as db:
        return ScanOptions.model_validate(db.get(Analysis, job_id).request_options or {})


def _fail(job, message):
    job.status, job.active_session_id, job.lease_until = "failed", None, None
    job.completed_at, job.error = utcnow(), message


def claim(factory, settings, audit=None):
    now = utcnow()
    with LIFECYCLE_LOCK, factory.begin() as db:
        for stale in db.scalars(
            select(Analysis)
            .where(Analysis.status == "running", Analysis.lease_until < now)
            .with_for_update(skip_locked=True)
        ):
            _fail(stale, "Analysis was interrupted. Please capture a new image.")
            if audit:
                audit.event("analysis_recovered", analysis_id=stale.id, outcome="failed")
        job = db.scalar(
            select(Analysis)
            .where(Analysis.status == "queued")
            .order_by(Analysis.created_at, Analysis.id)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        if not job:
            return None
        try:
            require_allowed(db, job.session_id, cloud=settings.ai_mode in ("hf_space", "remote"))
        except Exception:
            _fail(job, "Permission was not granted or was revoked.")
            return job.id, None
        if job.privacy_state != "redacted":
            _fail(job, "Legacy image has no verified privacy processing.")
            return job.id, None
        if (job.expires_at and job.expires_at <= now) or now - job.created_at > timedelta(minutes=3):
            _fail(job, "This capture expired in the queue. Please capture a new image.")
            return job.id, None
        if (job.mode, job.model, job.revision) != model_identity(settings):
            _fail(job, "The AI configuration changed. Please capture a new image.")
            return job.id, None
        job.status = "running"
        job.lease_until = now + timedelta(seconds=settings.provider_timeout_seconds + 30)
        return job.id, job.image_path


def finish(factory, job_id, *, result=None, error=None, embedding=None, embedding_model=None):
    with LIFECYCLE_LOCK, factory.begin() as db:
        job = db.scalar(select(Analysis).where(Analysis.id == job_id).with_for_update())
        if not job or job.status != "running":
            return "discarded"
        try:
            require_allowed(db, job.session_id)
        except Exception:
            return "discarded"
        if job.expires_at and job.expires_at <= utcnow():
            _fail(job, "Frame expired before analysis completed.")
            return "failed"
        if error:
            _fail(job, error)
            return "failed"
        job.result = result
        job.embedding, job.embedding_model = embedding, embedding_model
        job.search_text = " ".join(
            [
                result["description"],
                *result["readable_text"],
                *(o["label"] for o in result["objects"]),
                *(o.get('source_label', '') for o in result['objects']),
                *(o["detail"] for o in result["objects"]),
                *(s["text"] for s in result["signs"]),
                *(s["meaning"] for s in result["signs"]),
                *(f["label"] for f in result.get("findings", [])),
                *(f["detail"] for f in result.get("findings", [])),
                *(f["evidence"] for f in result.get("findings", [])),
                result.get("find_result", {}).get("target", ""),
            ]
        )
        job.status, job.completed_at = "completed", utcnow()
        job.active_session_id, job.lease_until = None, None

        return "completed"


async def process_one(factory, settings, provider, audit=None):
    claimed = await asyncio.to_thread(claim, factory, settings, audit)
    if claimed is None:
        return False
    job_id, path = claimed
    if path is None:
        if audit:
            audit.event("analysis_finished", analysis_id=job_id, outcome="failed")
        return True
    started = time.monotonic()
    outcome = "completed"
    try:
        options = await asyncio.to_thread(scan_options, factory, job_id)
        parsed = await asyncio.wait_for(
            provider.analyze(settings.media_dir / path, options), settings.provider_timeout_seconds
        )
        result = enrich_scene(parsed, options)
        if settings.ai_mode == "demo":
            result["alerts"] = []
        embedding = (
            await provider.embed_image(settings.media_dir / path)
            if hasattr(provider, "embed_image")
            else None
        )
        outcome = await asyncio.to_thread(
            finish,
            factory,
            job_id,
            result=result,
            embedding=embedding,
            embedding_model=settings.clip_model if embedding is not None else None,
        )
    except asyncio.CancelledError:
        # Preserve the running lease; the next worker marks it interrupted.
        raise
    except Exception as exc:
        outcome = "failed"
        logger.warning("Analysis %s failed (%s)", job_id, type(exc).__name__)
        error = (
            str(exc) if isinstance(exc, ProviderError) else "Analysis failed or timed out. Try a new capture."
        )
        outcome = await asyncio.to_thread(finish, factory, job_id, error=error)
    if audit:
        audit.event("analysis_finished", analysis_id=job_id, outcome=outcome,
                    duration_ms=round((time.monotonic() - started) * 1000))
    return True


def cleanup(factory, settings, audit=None):
    started = time.monotonic()
    cutoff = utcnow() - timedelta(hours=settings.temp_retention_hours)
    removed = []
    with LIFECYCLE_LOCK, factory.begin() as db:
        # Questions without image sources still have a bounded lifetime.
        db.execute(delete(Question).where(Question.expires_at <= utcnow()))
        rows = db.scalars(
            select(Analysis)
            .where(
                or_(
                    Analysis.expires_at <= utcnow(),
                    (Analysis.expires_at.is_(None) & (Analysis.created_at < cutoff)),
                ),
            )
            .with_for_update(skip_locked=True)
            .limit(200)
        )
        for row in rows:
            queue_deletion(db, row)
            removed.append(row.image_path)
            db.execute(delete(Question).where(Question.analysis_id == row.id))
            db.delete(row)
        db.flush()
        sessions = list(db.scalars(select(Analysis.session_id).distinct()))
        for session_id in sessions:
            overflow = db.scalars(
                select(Analysis)
                .where(Analysis.session_id == session_id)
                .order_by(Analysis.created_at.desc(), Analysis.id)
                .offset(settings.max_session_frames)
            )
            for row in overflow:
                queue_deletion(db, row)
                removed.append(row.image_path)
                db.execute(delete(Question).where(Question.analysis_id == row.id))
                db.delete(row)
    with LIFECYCLE_LOCK:
        pending = retry_deletions(factory, settings)
    # A crash between file creation and DB commit can leave an orphan. Exclude
    # recent files to avoid racing a new upload, and never traverse other folders.
    with factory() as db:
        known = set(db.scalars(select(Analysis.image_path)))
    for path in settings.media_dir.glob("*.jpg"):
        try:
            if not path.is_symlink() and path.name not in known and path.stat().st_mtime < time.time() - 3600:
                path.unlink(missing_ok=True)
        except OSError:
            logger.warning("Orphan media deletion will be retried")
    if audit:
        audit.event("retention_cleanup", count=len(removed), outcome="pending" if pending else "completed",
                    duration_ms=round((time.monotonic() - started) * 1000))
        if pending:
            audit.event("retention_delete_pending", count=pending, outcome="pending")


async def run_worker(factory, settings, provider, audit=None):
    while True:
        try:
            worked = await process_one(factory, settings, provider, audit)
            if not worked:
                await asyncio.sleep(0.5)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Worker unavailable (%s)", type(exc).__name__)
            await asyncio.sleep(2)


async def run_cleanup(factory, settings, audit=None, *, interval_seconds=60, retry_seconds=5):
    """Independent retention supervisor; no inference gate is held here.

    A cancelled to_thread await does not stop its thread. Drain the current
    sweep before lifespan disposes the engine or closes the audit handler.
    """
    while True:
        delay = interval_seconds
        work = asyncio.create_task(asyncio.to_thread(cleanup, factory, settings, audit))
        try:
            await asyncio.shield(work)
        except asyncio.CancelledError:
            with contextlib.suppress(Exception):
                await work
            raise
        except Exception as exc:
            logger.warning("Retention cleanup unavailable (%s); retrying", type(exc).__name__)
            if audit:
                audit.event("retention_cleanup_failed", outcome="failed")
            delay = retry_seconds
        await asyncio.sleep(delay)
