from pathlib import Path

from sqlalchemy import select

from .models import PendingDeletion


def queue_deletion(db, row):
    db.merge(PendingDeletion(image_path=row.image_path, session_id=row.session_id))


def retry_deletions(factory, settings, session_id=None):
    pending = 0
    with factory.begin() as db:
        query = select(PendingDeletion)
        if session_id is not None:
            query = query.where(PendingDeletion.session_id == str(session_id))
        for item in list(db.scalars(query)):
            # Only server-generated filenames within MEDIA_DIR are eligible.
            if Path(item.image_path).name != item.image_path:
                pending += 1
                continue
            try:
                (settings.media_dir / item.image_path).unlink(missing_ok=True)
                db.delete(item)
            except OSError:
                pending += 1
    return pending
