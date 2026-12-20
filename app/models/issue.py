"""Accessibility issue detail model."""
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
    from app.models.request import Request


class IssueCategory(enum.Enum):
    VIDEO_NO_CAPTIONS = "video_no_captions"
    WEBSITE_APP_INACCESSIBLE = "website_app_inaccessible"
    DOCUMENT_INACCESSIBLE = "document_inaccessible"
    MEETING_ROOM_UNSUITABLE = "meeting_room_unsuitable"
    AUDIO_ONLY_ANNOUNCEMENT = "audio_only_announcement"
    EQUIPMENT_FAILURE = "equipment_failure"
    PHYSICAL_ACCESS = "physical_access"
    OTHER = "other"


class IssueImpact(enum.Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class IssueDetail(db.Model):
    """Accessibility issue/barrier report details."""

    __tablename__ = "issue_details"

    request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("requests.id", ondelete="CASCADE"), primary_key=True
    )

    category: Mapped[IssueCategory] = mapped_column(
        SQLEnum(IssueCategory, name="issue_category_enum"), nullable=False
    )
    affected_system: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    impact_level: Mapped[IssueImpact] = mapped_column(
        SQLEnum(IssueImpact, name="issue_impact_enum"), nullable=False
    )
    workaround: Mapped[str | None] = mapped_column(Text, nullable=True)
    evidence_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # Routing
    owner_team_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("teams.id", ondelete="SET NULL"), nullable=True
    )

    # Resolution
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    resolution_notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Verification by reporter
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    verified_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    verification_confirmed: Mapped[bool | None] = mapped_column(nullable=True)

    # Relationships
    request: Mapped[Request] = relationship("Request", back_populates="issue_detail")
    owner_team: Mapped["Team | None"] = relationship("Team", foreign_keys=[owner_team_id])
    resolved_by: Mapped["User | None"] = relationship("User", foreign_keys=[resolved_by_id])
    verified_by: Mapped["User | None"] = relationship("User", foreign_keys=[verified_by_id])

    __table_args__ = (
        Index("ix_issue_category", "category"),
        Index("ix_issue_owner_team", "owner_team_id"),
        Index("ix_issue_impact", "impact_level"),
    )

    def __repr__(self) -> str:
        return f"<IssueDetail {self.request_id} {self.category.value}>"


class IssueVote(db.Model):
    """'Me too' votes on issues — unique per user per issue."""

    __tablename__ = "issue_votes"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    issue_request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("requests.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )

    # Relationships
    request: Mapped["Request"] = relationship("Request", back_populates="issue_votes")
    user: Mapped["User"] = relationship("User", back_populates="issue_votes")

    __table_args__ = (
        UniqueConstraint("issue_request_id", "user_id", name="uq_issue_vote"),
        Index("ix_issue_votes_issue", "issue_request_id"),
    )

    def __repr__(self) -> str:
        return f"<IssueVote issue={self.issue_request_id} user={self.user_id}>"


# Import at bottom to avoid circular imports
from app.models.role_permission import Team  # noqa: E402,F401
from app.models.user import User  # noqa: E402,F401