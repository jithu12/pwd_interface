"""Forms for issue reporting."""
from __future__ import annotations

from flask_wtf import FlaskForm
from wtforms import (
    SelectField,
    StringField,
    TextAreaField,
    HiddenField,
    BooleanField,
    DateField,
)
from wtforms.validators import DataRequired, Optional, Length, ValidationError

from app.models.issue import IssueCategory, IssueImpact


class IssueReportForm(FlaskForm):
    """Form for creating/editing an issue report."""

    category = SelectField(
        "Issue Category",
        choices=[("", "Select category")] + [(c.value, c.value.replace("_", " ").title()) for c in IssueCategory],
        validators=[DataRequired()],
    )
    affected_system = StringField(
        "Affected System / Location",
        validators=[DataRequired(), Length(max=255)],
        render_kw={"placeholder": "e.g., Building A - Level 3, Teams, Outlook, Intranet..."},
    )
    description = TextAreaField(
        "Description",
        validators=[DataRequired(), Length(max=3000)],
        render_kw={"placeholder": "Describe the accessibility issue in detail...", "rows": 5},
    )
    impact_level = SelectField(
        "Impact Level",
        choices=[("", "Select impact")] + [(i.value, i.value.replace("_", " ").title()) for i in IssueImpact],
        validators=[DataRequired()],
    )
    workaround = TextAreaField(
        "Workaround (if any)",
        validators=[Optional(), Length(max=2000)],
        render_kw={"placeholder": "Is there a temporary workaround you are using?", "rows": 3},
    )


class IssueActionForm(FlaskForm):
    """Base form for issue coordinator actions."""
    action_note = TextAreaField(
        "Notes",
        validators=[Optional()],
        render_kw={"placeholder": "Optional notes for this action", "rows": 2},
    )


class TriageAssignForm(IssueActionForm):
    """Form for triaging and assigning an issue."""
    assigned_to_id = SelectField(
        "Assign To",
        coerce=str,
        validators=[Optional()],
    )
    priority = SelectField(
        "Priority",
        choices=[
            ("", "Select priority"),
            ("low", "Low"),
            ("medium", "Medium"),
            ("high", "High"),
            ("urgent", "Urgent"),
        ],
        validators=[Optional()],
    )


class ResolveForm(IssueActionForm):
    """Form for resolving an issue."""
    resolution = TextAreaField(
        "Resolution Summary",
        validators=[DataRequired()],
        render_kw={"placeholder": "Describe how the issue was resolved...", "rows": 4},
    )
    resolution_type = SelectField(
        "Resolution Type",
        choices=[
            ("fixed", "Fixed"),
            ("workaround", "Workaround Provided"),
            ("wont_fix", "Won't Fix"),
            ("duplicate", "Duplicate"),
            ("not_reproducible", "Not Reproducible"),
        ],
        validators=[DataRequired()],
    )


class ReopenForm(IssueActionForm):
    """Form for reopening an issue."""
    reopen_reason = TextAreaField(
        "Reopen Reason",
        validators=[DataRequired()],
        render_kw={"placeholder": "Why is this issue being reopened?", "rows": 3},
    )


class VoteForm(FlaskForm):
    """Form for Me-too voting."""
    pass


class RevertForm(IssueActionForm):
    """Form for reverting an issue to a previous status."""
    target_status = SelectField(
        "Revert To",
        choices=[
            ("", "Select target status"),
            ("reported", "Reported"),
            ("triaged", "Triaged"),
            ("assigned", "Assigned"),
            ("in_progress", "In Progress"),
            ("resolved", "Resolved"),
        ],
        validators=[DataRequired()],
    )