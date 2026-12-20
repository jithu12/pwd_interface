"""Shared request header, events, and comments."""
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
    from app.models.interpreter import InterpreterRequestDetail
    from app.models.accommodation import AccommodationRequestDetail
    from app.models.issue import IssueDetail


class RequestType(enum.Enum):
    INTERPRETER = "interpreter"
    ACCOMMODATION = "accommodation"
    ISSUE = "issue"


class RequestStatus(enum.Enum):
    # Shared states (superset — each type uses permitted subset)
    APPLIED = "applied"              # Interpreter: submitted by employee/manager
    SUBMITTED = "submitted"          # Interpreter: sent to V-Shesh
    IN_REVIEW = "in_review"          # Accommodation: under review
    NEEDS_INFORMATION = "needs_information"  # Accommodation: need more info
    APPROVED = "approved"            # Interpreter: V-Shesh approved; Accommodation: approved
    GATE_PASS_PENDING = "gate_pass_pending"  # Interpreter offline: Security gate-pass sent
    ASSIGNED = "assigned"            # Interpreter: interpreter assigned; Accommodation: work started
    CONFIRMED = "confirmed"          # Interpreter: meeting confirmed
    IN_PROGRESS = "in_progress"      # Accommodation/Issue: being worked on
    COMPLETED = "completed"          # All: done
    DECLINED = "declined"            # All: declined
    CANCELLED = "cancelled"          # All: cancelled by requester
    ESCALATED = "escalated"          # All: escalated
    UNFULFILLED = "unfulfilled"      # Interpreter: could not be fulfilled
    REOPENED = "reopened"            # Issue: reopened after closure
    REPORTED = "reported"            # Issue: initial state
    TRIAGED = "triaged"              # Issue: triaged
    RESOLVED = "resolved"            # Issue: fix applied
    VERIFIED = "verified"            # Issue: reporter verified fix


class RequestPriority(enum.Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    URGENT = "urgent"


class Request(db.Model):
    """Shared request header — one row per request regardless of type."""

    __tablename__ = "requests"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    public_ref: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)
    request_type: Mapped[RequestType] = mapped_column(
        SQLEnum(RequestType, name="request_type_enum"), nullable=False
    )

    # People
    requester_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    subject_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    owner_team_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("teams.id", ondelete="SET NULL"), nullable=True
    )
    assignee_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    # Status & priority
    status: Mapped[RequestStatus] = mapped_column(
        SQLEnum(RequestStatus, name="request_status_enum"),
        default=RequestStatus.APPLIED,
        nullable=False,
    )
    priority: Mapped[RequestPriority] = mapped_column(
        SQLEnum(RequestPriority, name="request_priority_enum"),
        default=RequestPriority.MEDIUM,
        nullable=False,
    )

    # Dates
    target_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    requester: Mapped[User] = relationship("User", foreign_keys=[requester_id], back_populates="requested_requests")
    subject: Mapped[User] = relationship("User", foreign_keys=[subject_id], back_populates="subject_requests")
    owner_team: Mapped["Team | None"] = relationship("Team", foreign_keys=[owner_team_id])
    assignee: Mapped[User | None] = relationship("User", foreign_keys=[assignee_id], back_populates="assigned_requests")
    events: Mapped[list[RequestEvent]] = relationship(
        "RequestEvent", back_populates="request", cascade="all, delete-orphan", order_by="RequestEvent.created_at"
    )
    comments: Mapped[list[RequestComment]] = relationship(
        "RequestComment", back_populates="request", cascade="all, delete-orphan", order_by="RequestComment.created_at"
    )

    # Type-specific details (one-to-one, polymorphic via request_type)
    interpreter_detail: Mapped["InterpreterRequestDetail | None"] = relationship(
        "InterpreterRequestDetail", back_populates="request", cascade="all, delete-orphan", uselist=False
    )
    accommodation_detail: Mapped["AccommodationRequestDetail | None"] = relationship(
        "AccommodationRequestDetail", back_populates="request", cascade="all, delete-orphan", uselist=False
    )
    issue_detail: Mapped["IssueDetail | None"] = relationship(
        "IssueDetail", back_populates="request", cascade="all, delete-orphan", uselist=False
    )
    issue_votes: Mapped[list["IssueVote"]] = relationship(
        "IssueVote", back_populates="request", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_requests_subject_status", "subject_id", "status"),
        Index("ix_requests_assignee_status", "assignee_id", "status"),
        Index("ix_requests_type_status", "request_type", "status"),
        Index("ix_requests_created", "created_at"),
    )

    def __repr__(self) -> str:
        return f"<Request {self.public_ref} ({self.request_type.value})>"


class RequestEvent(db.Model):
    """Audit timeline for request status changes and actions."""

    __tablename__ = "request_events"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("requests.id", ondelete="CASCADE"), nullable=False
    )
    actor_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )

    from_status: Mapped[RequestStatus | None] = mapped_column(
        SQLEnum(RequestStatus, name="request_status_enum"), nullable=True
    )
    to_status: Mapped[RequestStatus | None] = mapped_column(
        SQLEnum(RequestStatus, name="request_status_enum"), nullable=True
    )
    action: Mapped[str] = mapped_column(String(100), nullable=False)  # e.g., "submit", "approve", "revert"
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    email_attempt_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("email_outbox.id", ondelete="SET NULL"), nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )

    # Relationships
    request: Mapped[Request] = relationship("Request", back_populates="events")
    actor: Mapped[User] = relationship("User", back_populates="request_events")
    email_attempt: Mapped["EmailOutbox | None"] = relationship("EmailOutbox")

    __table_args__ = (
        Index("ix_request_events_request", "request_id"),
        Index("ix_request_events_actor", "actor_id"),
    )

    def __repr__(self) -> str:
        return f"<RequestEvent {self.request_id} {self.action}>"


class RequestComment(db.Model):
    """Comments on a request — employee-visible or internal."""

    __tablename__ = "request_comments"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("requests.id", ondelete="CASCADE"), nullable=False
    )
    author_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )

    body: Mapped[str] = mapped_column(Text, nullable=False)
    visibility: Mapped[str] = mapped_column(
        String(20), default="employee", nullable=False
    )  # "employee" | "internal"

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    request: Mapped[Request] = relationship("Request", back_populates="comments")
    author: Mapped[User] = relationship("User", back_populates="comments")

    __table_args__ = (
        Index("ix_request_comments_request", "request_id"),
        Index("ix_request_comments_visibility", "request_id", "visibility"),
    )

    def __repr__(self) -> str:
        return f"<RequestComment {self.request_id} {self.visibility}>"


# Import at bottom to avoid circular imports
from app.models.role_permission import Team  # noqa: E402,F401
from app.models.interpreter import InterpreterRequestDetail  # noqa: E402,F401
from app.models.accommodation import AccommodationRequestDetail  # noqa: E402,F401
from app.models.issue import IssueDetail  # noqa: E402,F401
from app.models.email_outbox import EmailOutbox  # noqa: E402,F401