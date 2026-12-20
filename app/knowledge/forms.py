"""Forms for knowledge base."""
from __future__ import annotations

from flask_wtf import FlaskForm
from wtforms import (
    SelectField,
    StringField,
    TextAreaField,
    HiddenField,
    BooleanField,
    URLField,
)
from wtforms.validators import DataRequired, Optional, Length, URL


class GuideForm(FlaskForm):
    """Form for creating/editing a guide."""

    slug = StringField(
        "Slug",
        validators=[DataRequired(), Length(max=100)],
        render_kw={"placeholder": "e.g., teams-captions-setup, windows-accessibility"},
    )
    title = StringField(
        "Title",
        validators=[DataRequired(), Length(max=255)],
        render_kw={"placeholder": "How to Enable Live Captions in Teams"},
    )
    category = SelectField(
        "Category",
        choices=[
            ("", "Select category"),
            ("teams", "Teams"),
            ("windows", "Windows"),
            ("m365", "Microsoft 365"),
            ("everyday", "Everyday Tools"),
        ],
        validators=[DataRequired()],
    )
    content_md = TextAreaField(
        "Content (Markdown)",
        validators=[DataRequired()],
        render_kw={"placeholder": "Write your guide in Markdown...", "rows": 20},
    )
    video_url = URLField(
        "Video URL (optional)",
        validators=[Optional(), URL(), Length(max=500)],
        render_kw={"placeholder": "https://youtube.com/... or https://vimeo.com/..."},
    )
    use_dummy_video = BooleanField(
        "Use Dummy Video",
        default=False,
        description="Use the built-in sample video instead of a custom URL"
    )
    remove_video = BooleanField(
        "Remove Video",
        default=False,
        description="Remove any existing video from this guide"
    )
    is_published = BooleanField("Published", default=False)


class PhraseTemplateForm(FlaskForm):
    """Form for creating/editing a phrase template."""

    category = SelectField(
        "Category",
        choices=[
            ("", "Select category"),
            ("ask_repeat", "Ask to Repeat"),
            ("ask_text", "Ask for Text/Chat"),
            ("meeting_setup", "Meeting Setup"),
            ("give_context", "Give Context"),
        ],
        validators=[DataRequired()],
    )
    phrase_text = TextAreaField(
        "Phrase",
        validators=[DataRequired(), Length(max=500)],
        render_kw={"placeholder": "e.g., 'Could you please repeat that? I didn't catch it.'", "rows": 3},
    )
    is_shared = BooleanField("Shared with team", default=False)