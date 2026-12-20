"""Accessibility preferences and sharing model."""
from __future__ import annotations

import enum
import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import (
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
    from app.models.user import User


class PreferenceCategory(enum.Enum):
    COMMUNICATION = "communication"
    MEETINGS = "meetings"
    VISUAL_COMMUNICATION = "visual_communication"
    MATERIALS = "materials"
    CALLS_MESSAGES = "calls_messages"
    WORKSPACE = "workspace"
    OTHER = "other"


class PreferenceVisibility(enum.Enum):
    PRIVATE = "private"
    MANAGER = "manager"
    TEAM = "team"
    MEETING_INVITES = "meeting_invites"
    ACCESSIBILITY_TEAM = "accessibility_team"


class Preference(db.Model):
    """Practical workplace preference (not medical)."""

    __tablename__ = "preferences"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )

    category: Mapped[PreferenceCategory] = mapped_column(
        SQLEnum(PreferenceCategory, name="preference_category_enum"), nullable=False
    )
    option_key: Mapped[str] = mapped_column(String(100), nullable=False)  # e.g., "teams_chat_preferred"
    free_text: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Visibility — who can see this preference
    visibility: Mapped[PreferenceVisibility] = mapped_column(
        SQLEnum(PreferenceVisibility, name="preference_visibility_enum"),
        default=PreferenceVisibility.PRIVATE,
        nullable=False,
    )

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
    user: Mapped[User] = relationship("User", back_populates="preferences")

    __table_args__ = (
        UniqueConstraint("user_id", "category", "option_key", name="uq_user_preference"),
        Index("ix_preferences_user_visibility", "user_id", "visibility"),
    )

    def __repr__(self) -> str:
        return f"<Preference {self.user_id} {self.category.value}.{self.option_key}>"


class PreferenceShare(db.Model):
    """Scoped, expirable, revocable access grant for preferences."""

    __tablename__ = "preference_shares"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    grantor_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    grantee_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    # Or share with a team
    team_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("teams.id", ondelete="CASCADE"), nullable=True
    )

    # What is shared
    category: Mapped[PreferenceCategory | None] = mapped_column(
        SQLEnum(PreferenceCategory, name="preference_category_enum"), nullable=True
    )
    # If null, share all categories

    # Grant metadata
    scope: Mapped[str] = mapped_column(String(100), nullable=False)  # e.g., "view", "meeting_context"
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )

    # Relationships
    grantor: Mapped[User] = relationship("User", foreign_keys=[grantor_id], back_populates="preference_shares_granted")
    grantee: Mapped[User | None] = relationship("User", foreign_keys=[grantee_id], back_populates="preference_shares_received")
    team: Mapped["Team | None"] = relationship("Team", foreign_keys=[team_id])

    __table_args__ = (
        Index("ix_preference_shares_grantor", "grantor_id"),
        Index("ix_preference_shares_grantee", "grantee_id"),
        Index("ix_preference_shares_team", "team_id"),
    )

    def is_valid(self) -> bool:
        """Check if share is currently valid."""
        now = datetime.now(timezone.utc)
        if self.revoked_at and self.revoked_at <= now:
            return False
        if self.expires_at and self.expires_at <= now:
            return False
        return True

    def __repr__(self) -> str:
        target = self.grantee_id or self.team_id
        return f"<PreferenceShare grantor={self.grantor_id} target={target}>"


# Import at bottom to avoid circular imports
from app.models.role_permission import Team  # noqa: E402,F401
from app.models.user import User  # noqa: E402,F401