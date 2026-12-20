"""Email outbox for idempotent, retryable email sending."""
from __future__ import annotations

import enum
import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    Integer,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db

if TYPE_CHECKING:
    from app.models.request import Request


class EmailStatus(enum.Enum):
    PENDING = "pending"
    SENT = "sent"
    FAILED = "failed"


class EmailOutbox(db.Model):
    """Outbox pattern for reliable email delivery."""

    __tablename__ = "email_outbox"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )

    # Idempotency key — unique per logical email send
    idempotency_key: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)

    # Template identification
    template_name: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    template_version: Mapped[int] = mapped_column(default=1, nullable=False)

    # Recipients
    to_addresses: Mapped[str] = mapped_column(Text, nullable=False)  # JSON array
    cc_addresses: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON array
    bcc_addresses: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Content
    subject: Mapped[str] = mapped_column(String(500), nullable=False)
    body_text: Mapped[str] = mapped_column(Text, nullable=False)
    body_html: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Status & tracking
    status: Mapped[EmailStatus] = mapped_column(
        default=EmailStatus.PENDING, nullable=False, index=True
    )
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    smtp_response: Mapped[str | None] = mapped_column(Text, nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Context
    related_request_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("requests.id", ondelete="SET NULL"), nullable=True, index=True
    )
    sent_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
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
    related_request: Mapped[Request | None] = relationship("Request")
    sent_by: Mapped["User | None"] = relationship("User")

    __table_args__ = (
        Index("ix_email_outbox_status_created", "status", "created_at"),
    )

    def __repr__(self) -> str:
        return f"<EmailOutbox {self.template_name} {self.status.value}>"


# Import at bottom to avoid circular imports
from app.models.user import User  # noqa: E402,F401
from app.models.request import Request  # noqa: E402,F401