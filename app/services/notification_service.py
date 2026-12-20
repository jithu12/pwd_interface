"""In-app visual notification service (Deaf & HoH first — zero audio dependency)."""
from __future__ import annotations

from uuid import UUID

from app.extensions import db
from app.models.content import Notification
from app.models.role_permission import Role, UserRole


def notify_user(
    user_id: UUID,
    *,
    notif_type: str,
    title: str,
    body: str,
    request_id: UUID | None = None,
) -> Notification:
    """Create an in-app notification record (caller commits session)."""
    notif = Notification(
        user_id=user_id,
        request_id=request_id,
        type=notif_type,
        title=title[:255],
        body=body,
    )
    db.session.add(notif)
    return notif


def notify_coordinators(
    *,
    notif_type: str,
    title: str,
    body: str,
    request_id: UUID | None = None,
    exclude_user_id: UUID | None = None,
) -> int:
    """Notify all active users with the `coordinator` role."""
    rows = (
        db.session.query(UserRole.user_id)
        .join(Role, Role.id == UserRole.role_id)
        .filter(Role.name == "coordinator", UserRole.is_active.is_(True))
        .distinct()
        .all()
    )
    count = 0
    for (uid,) in rows:
        if exclude_user_id and uid == exclude_user_id:
            continue
        notify_user(uid, notif_type=notif_type, title=title, body=body, request_id=request_id)
        count += 1
    return count
