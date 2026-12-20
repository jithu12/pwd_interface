"""Media models: uploaded videos and media library."""
from __future__ import annotations

import enum
import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import (
    DateTime,
    Enum,
    ForeignKey,
    Index,
    String,
    Text,
    BigInteger,
    Boolean,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db

if TYPE_CHECKING:
    from app.models.user import User


class VideoCategory(str, enum.Enum):
    """Categories for organizing videos across different sections."""
    GENERAL = "general"                    # General videos
    TOOLKIT_TEAMS = "toolkit_teams"        # Accessibility Toolkit - Teams
    TOOLKIT_WINDOWS = "toolkit_windows"    # Accessibility Toolkit - Windows
    TOOLKIT_M365 = "toolkit_m365"          # Accessibility Toolkit - Microsoft 365
    TOOLKIT_EVERYDAY = "toolkit_everyday"  # Accessibility Toolkit - Everyday Tools
    INTERPRETER = "interpreter"            # Interpreter / V-Shesh videos
    ISL_BASICS = "isl_basics"              # ISL Basics (Indian Sign Language)
    ACCESSIBILITY_CHECKER = "accessibility_checker"  # Accessibility Checker tool videos


class Media(db.Model):
    """Uploaded media file (video) in the media library."""

    __tablename__ = "media"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )

    # Generated filename (YYYYMMDD_HHMMSS[_suffix].mp4)
    filename: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)

    # Original filename as uploaded by user
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)

    # Optional title and description
    title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Video category for section placement
    video_category: Mapped[VideoCategory] = mapped_column(
        Enum(VideoCategory, name="video_category", native_enum=False),
        default=VideoCategory.GENERAL,
        nullable=False,
        index=True,
    )

    # File metadata
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)  # video/mp4
    file_format: Mapped[str] = mapped_column(String(50), nullable=False)  # mp4
    file_size: Mapped[int] = mapped_column(BigInteger, nullable=False)  # bytes
    width: Mapped[int | None] = mapped_column(nullable=True)  # 1920
    height: Mapped[int | None] = mapped_column(nullable=True)  # 1080
    duration: Mapped[float | None] = mapped_column(nullable=True)  # seconds

    # Upload tracking
    uploaded_by_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )

    # Publication status
    is_published: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Relationships
    uploaded_by: Mapped[User] = relationship("User")

    __table_args__ = (
        Index("ix_media_uploaded_by_uploaded_at", "uploaded_by_id", "uploaded_at"),
        Index("ix_media_published_uploaded", "is_published", "uploaded_at"),
        Index("ix_media_category_published", "video_category", "is_published"),
    )

    @property
    def category_display_name(self) -> str:
        """Return human-readable category name."""
        names = {
            VideoCategory.GENERAL: "General",
            VideoCategory.TOOLKIT_TEAMS: "Toolkit: Teams",
            VideoCategory.TOOLKIT_WINDOWS: "Toolkit: Windows",
            VideoCategory.TOOLKIT_M365: "Toolkit: Microsoft 365",
            VideoCategory.TOOLKIT_EVERYDAY: "Toolkit: Everyday Tools",
            VideoCategory.INTERPRETER: "Interpreter / V-Shesh",
            VideoCategory.ISL_BASICS: "ISL Basics",
            VideoCategory.ACCESSIBILITY_CHECKER: "Accessibility Checker",
        }
        return names.get(self.video_category, self.video_category.value)

    @property
    def category_section(self) -> str:
        """Return the main section this category belongs to."""
        if self.video_category in (
            VideoCategory.TOOLKIT_TEAMS,
            VideoCategory.TOOLKIT_WINDOWS,
            VideoCategory.TOOLKIT_M365,
            VideoCategory.TOOLKIT_EVERYDAY,
        ):
            return "toolkit"
        return self.video_category.value

    def __repr__(self) -> str:
        return f"<Media {self.filename}>"

    @property
    def formatted_size(self) -> str:
        """Return human-readable file size."""
        size = self.file_size
        for unit in ["B", "KB", "MB", "GB"]:
            if size < 1024.0:
                return f"{size:.1f} {unit}"
            size /= 1024.0
        return f"{size:.1f} TB"

    @property
    def formatted_duration(self) -> str:
        """Return human-readable duration."""
        if not self.duration:
            return "Unknown"
        minutes = int(self.duration // 60)
        seconds = int(self.duration % 60)
        if minutes >= 60:
            hours = int(minutes // 60)
            minutes = minutes % 60
            return f"{hours}:{minutes:02d}:{seconds:02d}"
        return f"{minutes}:{seconds:02d}"


# Import at bottom to avoid circular imports
from app.models.user import User  # noqa: F402,F401