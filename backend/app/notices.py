import re
from hashlib import sha256
from typing import Annotated, Literal
from unicodedata import normalize
from uuid import UUID

from pydantic import BaseModel, StringConstraints, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import aliased

from .models import Analysis, NoticeReference, utcnow
from .schemas import OcrRegion, iso
from .sign_straightening import ROOM_LABEL


class NoticeRequest(BaseModel):
    action: Literal["remember", "compare"]
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
    analysis_id: UUID | None = None
    language: Literal["en", "fr"] = "en"


MESSAGES = {
    "en": {
        "remembered": "I’ll remember this photo as {name} until it expires.",
        "missing_reference": "I have no current reference for {name}. Take a clear photo and remember it first.",
        "needs_photo": "Take a new photo of the same notice, then compare again.",
        "pending": "This photo is still being analysed. Wait for the reading, then try again.",
        "retake_reference": "I couldn’t read this photo clearly. Retake it with the whole notice in view, then remember it.",
        "retake_comparison": "I couldn’t reliably compare these photos. Retake the latest photo with the same notice and every line visible.",
        "same": "I read the same text in both photos.",
        "room": "The room changed from {before} to {after}.",
        "line": "The text changed from “{before}” to “{after}”.",
    },
    "fr": {
        "remembered": "Je garde cette photo sous le nom {name} jusqu’à son expiration.",
        "missing_reference": "Je n’ai pas de photo de référence pour {name}. Prenez une photo nette et mémorisez-la d’abord.",
        "needs_photo": "Prenez une nouvelle photo du même panneau, puis relancez la comparaison.",
        "pending": "L’analyse de cette photo est en cours. Attendez la lecture, puis réessayez.",
        "retake_reference": "Je n’ai pas pu lire cette photo clairement. Reprenez-la avec le panneau entier, puis mémorisez-la.",
        "retake_comparison": "Je n’ai pas pu comparer ces photos de façon fiable. Reprenez la dernière photo du même panneau avec toutes les lignes visibles.",
        "same": "J’ai lu le même texte sur les deux photos.",
        "room": "La salle a changé de {before} à {after}.",
        "line": "Le texte est passé de « {before} » à « {after} ».",
    },
}
_ROOM_WORD = re.compile(r"room|salle", re.I)


def normalized_text(text):
    return " ".join(normalize("NFKC", text).casefold().split())


def readable_regions(result):
    result = result or {}
    if (result.get("image_quality") or {}).get("issues"):
        return []
    try:
        regions = [OcrRegion.model_validate(region) for region in result.get("ocr_evidence", [])]
    except (TypeError, ValidationError):
        return []
    # Scores are OCR engine scores. Treat any weak line as incomplete evidence.
    return regions if all(region.score >= .75 and normalized_text(region.text) for region in regions) else []


def compare_regions(before, after, language):
    messages = MESSAGES[language]
    left = [normalized_text(region.text) for region in before]
    right = [normalized_text(region.text) for region in after]
    if left and left == right:
        return "same", messages["same"], []

    # A shared line provides a match for the notice. Require aligned OCR so a
    # missing or reordered line does not get announced as an edit.
    anchored = any(a == b and sum(c.isalpha() for c in a) >= 4 for a, b in zip(left, right))
    common = set(left) & set(right)
    moved_line = any(a != b and (a in common or b in common) for a, b in zip(left, right))
    if not anchored or len(left) != len(right) or moved_line:
        return "retake_comparison", messages["retake_comparison"], []
    changed = [i for i, (a, b) in enumerate(zip(left, right)) if a != b]
    updates = []
    for i in changed:
        old = " ".join(before[i].text.split())
        new = " ".join(after[i].text.split())
        old_room, new_room = ROOM_LABEL.fullmatch(old), ROOM_LABEL.fullmatch(new)
        if (_ROOM_WORD.fullmatch(old) and new_room) or (_ROOM_WORD.fullmatch(new) and old_room):
            return "retake_comparison", messages["retake_comparison"], []
        if old_room and new_room and old_room[2].casefold() != new_room[2].casefold():
            updates.append(messages["room"].format(before=old_room[2], after=new_room[2]))
        else:
            updates.append(messages["line"].format(before=old, after=new))
    return "changed", " ".join(updates), changed


def photo_available(photo, now, media_dir):
    return (
        photo is not None and photo.privacy_state == "redacted" and photo.expires_at is not None
        and photo.expires_at > now and bool(photo.image_path) and (media_dir / photo.image_path).is_file()
    )


def source(photo, regions=()):
    return {
        "id": photo.id,
        "captured_at": iso(photo.captured_at),
        "highlights": [{"text": region.text, "box": region.box} for region in regions],
    }


def notice_result(name, language, outcome):
    return {"name": name, "language": language, "outcome": outcome,
            "answer": MESSAGES[language][outcome].format(name=name)}


def serialize_reference(reference, before, after):
    language = reference.language
    if after is None:
        return notice_result(reference.name, language, "remembered") | {
            "before": source(before), "expires_at": iso(before.expires_at),
        }
    left, right = readable_regions(before.result), readable_regions(after.result)
    outcome, answer, changed = compare_regions(left, right, language)
    return {
        "name": reference.name, "language": language, "outcome": outcome, "answer": answer,
        "before": source(before, [left[i] for i in changed]),
        "after": source(after, [right[i] for i in changed]),
        "expires_at": iso(min(before.expires_at, after.expires_at)),
    }


def update_notice(db, session_id, request, media_dir):
    name = " ".join(request.name.split())
    key = sha256(normalized_text(name).encode()).hexdigest()
    now = utcnow()
    reference = db.get(NoticeReference, (session_id, key))
    before = db.get(Analysis, reference.before_id) if reference else None
    if request.action == "compare" and not photo_available(before, now, media_dir):
        return notice_result(name, request.language, "missing_reference")

    photos = select(Analysis).where(
        Analysis.session_id == session_id, Analysis.privacy_state == "redacted", Analysis.expires_at > now,
    )
    if request.analysis_id:
        photos = photos.where(Analysis.id == str(request.analysis_id))
    photo = db.scalar(photos.order_by(Analysis.captured_at.desc(), Analysis.sequence.desc()).limit(1).with_for_update())
    if not photo_available(photo, now, media_dir) or (request.action == "compare" and photo.captured_at <= before.captured_at):
        return notice_result(name, request.language, "needs_photo")
    if photo.status in ("queued", "running"):
        return notice_result(name, request.language, "pending")

    if request.action == "remember":
        if not readable_regions(photo.result):
            return notice_result(name, request.language, "retake_reference")
        if reference is None:
            reference = NoticeReference(session_id=session_id, name_key=key)
            db.add(reference)
        reference.name, reference.before_id, reference.after_id = name, photo.id, None
        before, after = photo, None
    else:
        reference.after_id = photo.id
        after = photo
    reference.language, reference.updated_at = request.language, now
    return serialize_reference(reference, before, after)


def list_notices(db, session_id, media_dir):
    now = utcnow()
    before, after = aliased(Analysis), aliased(Analysis)
    references = db.execute(
        select(NoticeReference, before, after)
        .join(before, NoticeReference.before_id == before.id)
        .outerjoin(after, (NoticeReference.after_id == after.id) & (after.session_id == session_id))
        .where(NoticeReference.session_id == session_id, before.session_id == session_id,
               before.privacy_state == "redacted", before.expires_at > now)
        .order_by(NoticeReference.updated_at.desc(), NoticeReference.name_key)
        .limit(30)
    )
    return [
        serialize_reference(reference, baseline, latest if photo_available(latest, now, media_dir) else None)
        for reference, baseline, latest in references
        if photo_available(baseline, now, media_dir)
    ]
