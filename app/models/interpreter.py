"""Interpreter request detail model."""
from __future__ import annotations

import enum
import uuid
from datetime import date, datetime, time, timezone
from typing import TYPE_CHECKING

from sqlalchemy import (
    Date,
    DateTime,
    Enum as SQLEnum,
    ForeignKey,
    Index,
    String,
    Text,
    Time,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db

if TYPE_CHECKING:
    from app.models.request import Request


class MeetingMode(enum.Enum):
    ONLINE = "online"
    OFFLINE = "offline"


class MeetingCategory(enum.Enum):
    ONE_ON_ONE = "1:1"
    TEAM_MEETING = "team_meeting"
    TRAINING = "training"
    TOWN_HALL = "town_hall"
    HR_PERFORMANCE = "hr_performance"
    CLIENT_OTHER = "client_other"
    OTHER = "other"


class SupportType(enum.Enum):
    ISL = "isl"
    ASL = "asl"
    CART = "cart"
    NOTE_TAKER = "note_taker"


class SGOffice(enum.Enum):
    BENGALURU = "bengaluru"
    CHENNAI = "chennai"


class InterpreterRequestDetail(db.Model):
    """One-time interpreter request details (no recurrence in MVP)."""

    __tablename__ = "interpreter_request_details"

    request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("requests.id", ondelete="CASCADE"), primary_key=True
    )

    # Meeting basics
    sg_office: Mapped[SGOffice] = mapped_column(
        SQLEnum(SGOffice, name="sg_office_enum"), nullable=False
    )
    meeting_mode: Mapped[MeetingMode] = mapped_column(
        SQLEnum(MeetingMode, name="meeting_mode_enum"), nullable=False
    )
    meeting_title: Mapped[str] = mapped_column(String(255), nullable=False)
    meeting_date: Mapped[date] = mapped_column(Date, nullable=False)
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    end_time: Mapped[time | None] = mapped_column(Time, nullable=True)
    duration_minutes: Mapped[int | None] = mapped_column(nullable=True)
    timezone: Mapped[str] = mapped_column(String(50), default="Asia/Kolkata", nullable=False)
    meeting_category: Mapped[MeetingCategory] = mapped_column(
        SQLEnum(MeetingCategory, name="meeting_category_enum"), nullable=False
    )

    # Support needed
    support_type: Mapped[SupportType] = mapped_column(
        SQLEnum(SupportType, name="support_type_enum"), nullable=False
    )

    # Online meeting details
    meeting_link: Mapped[str | None] = mapped_column(String(500), nullable=True)

    # Offline meeting details
    venue_building: Mapped[str | None] = mapped_column(String(255), nullable=True)
    venue_address: Mapped[str | None] = mapped_column(Text, nullable=True)
    venue_floor_room: Mapped[str | None] = mapped_column(String(100), nullable=True)
    venue_arrival_instructions: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Optional preparation
    agenda: Mapped[str | None] = mapped_column(Text, nullable=True)
    preparation_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    preferred_interpreter_name: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # V-Shesh approval (manually recorded)
    vshesh_approval_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    vshesh_approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    vshesh_approved_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    # Security gate-pass approval (offline only, manually recorded)
    security_approval_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    security_approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    security_approved_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    # Assignment & completion
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    assigned_interpreter_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    request: Mapped[Request] = relationship("Request", back_populates="interpreter_detail")
    vshesh_approved_by: Mapped["User | None"] = relationship("User", foreign_keys=[vshesh_approved_by_id])
    security_approved_by: Mapped["User | None"] = relationship("User", foreign_keys=[security_approved_by_id])

    __table_args__ = (
        Index("ix_interpreter_meeting_date", "meeting_date"),
        Index("ix_interpreter_sg_office", "sg_office"),
        Index("ix_interpreter_meeting_mode", "meeting_mode"),
    )

    def __repr__(self) -> str:
        return f"<InterpreterDetail {self.request_id} {self.meeting_mode.value}>"


# Import at bottom to avoid circular imports
from app.models.user import User  # noqa: E402,F401