"""Session emergency alerts for signed-in dashboard administrators."""

import asyncio
from datetime import timedelta
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException, Response
from sqlalchemy import select

from .accounts import session_access
from .consent import require_allowed
from .models import Account, CaptureSession, utcnow


def register_emergency(app, hub, authorize):
    alerts = {}
    path = "/sessions/{identifier}/emergency"

    def prune():
        cutoff = utcnow() - timedelta(minutes=15)
        for identifier, alert in list(alerts.items()):
            if alert["created_at"] <= cutoff:
                del alerts[identifier]

    def check_shared(identifier, actor, *, sender=False):
        with hub.factory() as db:
            row = session_access(db, identifier, actor, shared=not sender)
            if not row.admin_view_allowed or row.owner_id is None or row.consent != "allowed":
                raise HTTPException(403, "Share the session with a dashboard administrator first.")
            if sender:
                require_allowed(db, identifier, capture=True)

    def owners(identifiers):
        with hub.factory() as db:
            return dict(db.execute(
                select(CaptureSession.id, Account.username)
                .join(Account, Account.id == CaptureSession.owner_id)
                .where(CaptureSession.id.in_(identifiers), CaptureSession.consent == "allowed",
                       CaptureSession.admin_view_allowed.is_(True))
            ).all())

    def require_admin(actor):
        if actor.role != "admin":
            raise HTTPException(403, "Administrator access required.")

    @app.post(path, status_code=202)
    async def send_emergency(identifier: UUID, actor=Depends(authorize)):
        await asyncio.to_thread(check_shared, identifier, actor, sender=True)
        session_id = str(identifier)
        session = hub.sessions.get(session_id)
        if session is None or session.closed:
            raise HTTPException(409, "Start a shared live camera session first.")
        prune()
        if session_id not in alerts:
            alerts[session_id] = {
                "id": str(uuid4()), "session_id": session_id, "created_at": utcnow(),
            }
        return alerts[session_id]

    @app.get("/admin/emergency-alerts")
    async def list_emergencies(actor=Depends(authorize)):
        require_admin(actor)
        prune()
        if not alerts:
            return {"items": []}
        current = await asyncio.to_thread(owners, list(alerts))
        return {"items": [dict(alert, owner=current[identifier])
                          for identifier, alert in alerts.items() if identifier in current]}

    @app.delete(path + "/{alert_id}", status_code=204)
    async def acknowledge_emergency(identifier: UUID, alert_id: UUID, actor=Depends(authorize)):
        require_admin(actor)
        await asyncio.to_thread(check_shared, identifier, actor)
        session_id = str(identifier)
        alert = alerts.get(session_id)
        if alert and alert["id"] == str(alert_id):
            del alerts[session_id]
        return Response(status_code=204)
