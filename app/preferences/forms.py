"""Forms for preferences (Accessibility Passport)."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from flask_wtf import FlaskForm
from wtforms import (
    SelectField,
    StringField,
    TextAreaField,
    HiddenField,
    BooleanField,
    DateField,
    SubmitField,
)
from wtforms.validators import DataRequired, Optional, Length, ValidationError

from app.models.preference import PreferenceCategory, PreferenceVisibility


class PreferenceForm(FlaskForm):
    """Form for creating/editing a preference."""

    category = SelectField(
        "Category",
        choices=[("", "Select category")] + [(c.value, c.value.replace("_", " ").title()) for c in PreferenceCategory],
        validators=[DataRequired()],
    )
    option_key = StringField(
        "Preference Key",
        validators=[DataRequired(), Length(max=100)],
        render_kw={"placeholder": "e.g., caption_language, meeting_reminder_minutes..."},
    )
    free_text = TextAreaField(
        "Value / Details",
        validators=[DataRequired(), Length(max=2000)],
        render_kw={"placeholder": "Describe your preference...", "rows": 4},
    )
    visibility = SelectField(
        "Visibility",
        choices=[("", "Select visibility")] + [(v.value, v.value.replace("_", " ").title()) for v in PreferenceVisibility],
        validators=[DataRequired()],
        default=PreferenceVisibility.PRIVATE.value,
    )


class PreferenceShareForm(FlaskForm):
    """Form for sharing a preference with someone."""

    grantee_id = SelectField(
        "Share With",
        coerce=str,
        validators=[DataRequired()],
    )
    expires_at = DateField(
        "Expires On",
        validators=[Optional()],
        format="%Y-%m-%d",
        render_kw={"placeholder": "Optional expiry date"},
    )
    permissions = SelectField(
        "Permissions",
        choices=[
            ("view", "View Only"),
            ("view_edit", "View & Edit"),
        ],
        validators=[DataRequired()],
        default="view",
    )


class BulkPreferenceForm(FlaskForm):
    """Form for bulk preference operations."""
    pass