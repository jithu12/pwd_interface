"""Forms for the Community Blog / Social Media page."""
from __future__ import annotations

from flask_wtf import FlaskForm
from flask_wtf.file import FileAllowed, FileField
from wtforms import BooleanField, SelectField, StringField, TextAreaField
from wtforms.validators import DataRequired, Length, Optional

from app.models.blog import BLOG_CATEGORY_LABELS, BlogCategory


class BlogPostForm(FlaskForm):
    """Create or edit a community blog post with optional cover image."""

    title = StringField(
        "Title",
        validators=[DataRequired(), Length(max=200)],
        render_kw={"placeholder": "Write an engaging headline..."},
    )
    category = SelectField(
        "Category",
        choices=[(cat.value, label) for cat, label in BLOG_CATEGORY_LABELS.items()],
        validators=[DataRequired()],
    )
    summary = TextAreaField(
        "Short Summary (optional)",
        validators=[Optional(), Length(max=500)],
        render_kw={
            "rows": 2,
            "placeholder": "A brief teaser shown on the community feed card...",
        },
    )
    content_md = TextAreaField(
        "Post Content",
        validators=[DataRequired()],
        render_kw={
            "rows": 12,
            "placeholder": "Write your story using Markdown (headings, bold text, lists, links)...",
        },
    )
    cover_image = FileField(
        "Cover Image (optional)",
        validators=[
            Optional(),
            FileAllowed(["jpg", "jpeg", "png", "webp", "gif"], "Allowed image types: JPG, PNG, WebP, GIF."),
        ],
    )
    remove_image = BooleanField("Remove current cover image")
    is_pinned = BooleanField("Pin post to top of the feed")
    is_published = BooleanField("Publish immediately", default=True)
