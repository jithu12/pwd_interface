"""Community blog / employee social feed models."""
from __future__ import annotations

import enum
import math
import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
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


class BlogCategory(str, enum.Enum):
    NEWS = "news"
    ACCESSIBILITY = "accessibility"
    STORIES = "stories"
    EVENTS = "events"
    TIPS = "tips"
    ANNOUNCEMENTS = "announcements"


BLOG_CATEGORY_LABELS = {
    BlogCategory.NEWS: "News & Updates",
    BlogCategory.ACCESSIBILITY: "Accessibility",
    BlogCategory.STORIES: "Employee Stories",
    BlogCategory.EVENTS: "Events",
    BlogCategory.TIPS: "Tips & Guides",
    BlogCategory.ANNOUNCEMENTS: "Announcements",
}


class BlogPost(db.Model):
    """Blog post / social feed entry authored by content editors & admins."""

    __tablename__ = "blog_posts"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(220), unique=True, nullable=False, index=True)
    summary: Mapped[str | None] = mapped_column(String(500), nullable=True)
    content_md: Mapped[str] = mapped_column(Text, nullable=False)

    category: Mapped[BlogCategory] = mapped_column(
        Enum(BlogCategory, name="blog_category", native_enum=False),
        default=BlogCategory.NEWS,
        nullable=False,
        index=True,
    )

    # Optional cover image
    image_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    image_original_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    image_mime_type: Mapped[str | None] = mapped_column(String(100), nullable=True)

    # Authorship & publication
    author_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    is_published: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    is_pinned: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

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
    author: Mapped[User] = relationship("User")
    likes: Mapped[list[BlogLike]] = relationship(
        "BlogLike", back_populates="post", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_blog_posts_published_created", "is_published", "is_pinned", "created_at"),
    )

    @property
    def category_label(self) -> str:
        return BLOG_CATEGORY_LABELS.get(self.category, self.category.value.replace("_", " ").title())

    @property
    def like_count(self) -> int:
        return len(self.likes)

    def is_liked_by(self, user_id: uuid.UUID | None) -> bool:
        if not user_id:
            return False
        return any(like.user_id == user_id for like in self.likes)

    @property
    def read_time_minutes(self) -> int:
        words = len((self.content_md or "").split())
        return max(1, math.ceil(words / 200))

    @property
    def excerpt(self) -> str:
        if self.summary and self.summary.strip():
            return self.summary.strip()
        raw = (self.content_md or "").replace("#", "").replace("*", "").replace("`", "").strip()
        raw = " ".join(raw.split())
        return (raw[:180] + "...") if len(raw) > 180 else raw

    def __repr__(self) -> str:
        return f"<BlogPost {self.slug}>"


class BlogLike(db.Model):
    """Per-user like reaction on a blog post."""

    __tablename__ = "blog_likes"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    post_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("blog_posts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )

    post: Mapped[BlogPost] = relationship("BlogPost", back_populates="likes")
    user: Mapped[User] = relationship("User")

    __table_args__ = (
        UniqueConstraint("post_id", "user_id", name="uq_blog_like_post_user"),
    )
