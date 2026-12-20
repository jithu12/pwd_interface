"""Models package - imports all models for SQLAlchemy registration."""
from __future__ import annotations

# Import all models to ensure they're registered with SQLAlchemy
from app.models.user import User  # noqa: F401
from app.models.role_permission import Role, Permission, UserRole, BuddyAssignment  # noqa: F401
from app.models.request import Request, RequestEvent, RequestComment  # noqa: F401
from app.models.interpreter import InterpreterRequestDetail  # noqa: F401
from app.models.accommodation import AccommodationRequestDetail  # noqa: F401
from app.models.issue import IssueDetail, IssueVote  # noqa: F401
from app.models.preference import Preference, PreferenceShare  # noqa: F401
from app.models.content import Guide, PhraseTemplate, Notification  # noqa: F401
from app.models.media import Media  # noqa: F401
from app.models.blog import BlogPost, BlogLike  # noqa: F401
from app.models.email_outbox import EmailOutbox  # noqa: F401
from app.models.audit import AuditLog  # noqa: F401

__all__ = [
    "User",
    "Role",
    "Permission",
    "UserRole",
    "BuddyAssignment",
    "Request",
    "RequestEvent",
    "RequestComment",
    "InterpreterRequestDetail",
    "AccommodationRequestDetail",
    "IssueDetail",
    "IssueVote",
    "Preference",
    "PreferenceShare",
    "Guide",
    "PhraseTemplate",
    "Notification",
    "Media",
    "BlogPost",
    "BlogLike",
    "EmailOutbox",
    "AuditLog",
]