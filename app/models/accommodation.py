"""Accommodation request detail model."""
from __future__ import annotations

import enum
import uuid
from datetime import date, datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import (
    Date,
    DateTime,
    Enum as SQLEnum,
    ForeignKey,
    Index,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db

if TYPE_CHECKING:
    from app.models.request import Request


class AccommodationCategory(enum.Enum):
    COMMUNICATION = "communication"
    EQUIPMENT = "equipment"
    WORKSPACE = "workspace"
    WORK_PATTERN = "work_pattern"
    ASSESSMENT_OTHER = "assessment_other"


class AccommodationDuration(enum.Enum):
    ONGOING = "ongoing"
    TEMPORARY = "temporary"
    TRIAL = "trial"


class AccommodationRequestDetail(db.Model):
    """Workplace accommodation request details."""

    __tablename__ = "accommodation_request_details"

    request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("requests.id", ondelete="CASCADE"), primary_key=True
    )

    category: Mapped[AccommodationCategory] = mapped_column(
        SQLEnum(AccommodationCategory, name="accommodation_category_enum"), nullable=False
    )
    subcategory: Mapped[str] = mapped_column(String(100), nullable=False)

    # What is needed
    description: Mapped[str] = mapped_column(Text, nullable=False)
    work_impact: Mapped[str] = mapped_column(Text, nullable=False)

    # Timing
    needed_by: Mapped[date | None] = mapped_column(Date, nullable=True)
    duration_type: Mapped[AccommodationDuration] = mapped_column(
        SQLEnum(AccommodationDuration, name="accommodation_duration_enum"),
        default=AccommodationDuration.ONGOING,
        nullable=False,
    )
    trial_review_date: Mapped[date | None] = mapped_column(Date, nullable=True)

    # Contact & evidence
    preferred_contact_method: Mapped[str | None] = mapped_column(String(100), nullable=True)
    evidence_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)  # Reference to secure storage

    # Review workflow
    reviewed_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Approval outcome
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approved_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    decline_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Assignment
    assignee_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Completion
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    # Relationships
    request: Mapped[Request] = relationship("Request", back_populates="accommodation_detail")
    reviewed_by: Mapped["User | None"] = relationship("User", foreign_keys=[reviewed_by_id])
    approved_by: Mapped["User | None"] = relationship("User", foreign_keys=[approved_by_id])
    assignee: Mapped["User | None"] = relationship("User", foreign_keys=[assignee_id])
    completed_by: Mapped["User | None"] = relationship("User", foreign_keys=[completed_by_id])

    __table_args__ = (
        Index("ix_accommodation_category", "category"),
        Index("ix_accommodation_needed_by", "needed_by"),
    )

    def __repr__(self) -> str:
        return f"<AccommodationDetail {self.request_id} {self.category.value}>"


# Import at bottom to avoid circular imports
from app.models.user import User  # noqa: E402,F401