"""User model and authentication."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from flask_login import UserMixin
from sqlalchemy import (
    Boolean,
    DateTime,
    Enum as SQLEnum,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db

if TYPE_CHECKING:
    from app.models.role_permission import Role, UserRole


class User(UserMixin, db.Model):
    """User account — employees, managers, support staff."""

    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(255), nullable=False)
    avatar_url: Mapped[str | None] = mapped_column(String(500), nullable=True)

    # Profile
    sg_office: Mapped[str | None] = mapped_column(
        String(50), nullable=True
    )  # "bengaluru" | "chennai"
    job_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    department: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # Authentication
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_login_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Demo-only: role override for testing (never used in production)
    demo_role: Mapped[str | None] = mapped_column(String(50), nullable=True)

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    # Relationships
    user_roles: Mapped[list[UserRole]] = relationship(
        "UserRole", foreign_keys="UserRole.user_id", back_populates="user", cascade="all, delete-orphan"
    )
    requested_requests: Mapped[list["Request"]] = relationship(
        "Request", foreign_keys="Request.requester_id", back_populates="requester"
    )
    subject_requests: Mapped[list["Request"]] = relationship(
        "Request", foreign_keys="Request.subject_id", back_populates="subject"
    )
    assigned_requests: Mapped[list["Request"]] = relationship(
        "Request", foreign_keys="Request.assignee_id", back_populates="assignee"
    )
    request_events: Mapped[list["RequestEvent"]] = relationship(
        "RequestEvent", back_populates="actor"
    )
    comments: Mapped[list["RequestComment"]] = relationship(
        "RequestComment", back_populates="author"
    )
    issue_votes: Mapped[list["IssueVote"]] = relationship(
        "IssueVote", back_populates="user"
    )
    preferences: Mapped[list["Preference"]] = relationship(
        "Preference", back_populates="user", cascade="all, delete-orphan"
    )
    preference_shares_granted: Mapped[list["PreferenceShare"]] = relationship(
        "PreferenceShare", foreign_keys="PreferenceShare.grantor_id", back_populates="grantor"
    )
    preference_shares_received: Mapped[list["PreferenceShare"]] = relationship(
        "PreferenceShare", foreign_keys="PreferenceShare.grantee_id", back_populates="grantee"
    )
    notifications: Mapped[list["Notification"]] = relationship(
        "Notification", back_populates="user", cascade="all, delete-orphan"
    )
    audit_logs: Mapped[list["AuditLog"]] = relationship(
        "AuditLog", back_populates="actor"
    )

    def set_password(self, password: str) -> None:
        """Hash and set password."""
        import bcrypt
        self.password_hash = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()

    def check_password(self, password: str) -> bool:
        """Verify password against hash."""
        if not self.password_hash:
            return False
        import bcrypt
        return bcrypt.checkpw(password.encode(), self.password_hash.encode())

    def has_role(self, role_name: str, scope_id: uuid.UUID | None = None) -> bool:
        """Check if user has a role, optionally scoped to a team/org unit."""
        from app.models.role_permission import Role, UserRole

        query = db.session.query(UserRole).join(Role).filter(
            UserRole.user_id == self.id,
            Role.name == role_name,
            UserRole.is_active.is_(True),
        )
        if scope_id:
            query = query.filter(UserRole.scope_id == scope_id)
        return query.first() is not None

    def has_permission(self, perm_name: str, scope_id: uuid.UUID | None = None) -> bool:
        """Check if user has a permission via any role."""
        from app.models.role_permission import Permission, Role, UserRole

        query = db.session.query(UserRole).join(Role).join(Role.permissions).filter(
            UserRole.user_id == self.id,
            Permission.name == perm_name,
            UserRole.is_active.is_(True),
            Role.is_active.is_(True),
        )
        if scope_id:
            query = query.filter(UserRole.scope_id == scope_id)
        return query.first() is not None

    def get_managed_team_ids(self) -> list[uuid.UUID]:
        """Get team IDs where user is assigned as manager (via Team.manager_id or scoped manager role)."""
        from app.models.role_permission import Role, UserRole, Team

        team_ids = {
            t.id
            for t in db.session.query(Team.id).filter(Team.manager_id == self.id).all()
        }
        scoped_ids = {
            r.scope_id
            for r in db.session.query(UserRole.scope_id)
            .join(Role)
            .filter(
                UserRole.user_id == self.id,
                Role.name == "manager",
                UserRole.is_active.is_(True),
                UserRole.scope_id.isnot(None),
            )
            .all()
        }
        return list(team_ids | scoped_ids)

    def __repr__(self) -> str:
        return f"<User {self.email}>"


# Import at bottom to avoid circular imports
from app.models.request import Request  # noqa: F401,E402
from app.models.request import RequestEvent  # noqa: F401,E402
from app.models.request import RequestComment  # noqa: F401,E402
from app.models.preference import Preference  # noqa: F401,E402
from app.models.preference import PreferenceShare  # noqa: F401,E402
from app.models.content import Notification  # noqa: F401,E402
from app.models.audit import AuditLog  # noqa: F401,E402