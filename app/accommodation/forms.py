"""Forms for accommodation requests."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from flask_wtf import FlaskForm
from wtforms import (
    DateField,
    SelectField,
    StringField,
    TextAreaField,
    HiddenField,
    BooleanField,
)
from wtforms.validators import DataRequired, Optional, Length, ValidationError

from app.models.accommodation import AccommodationCategory, AccommodationDuration


class AccommodationRequestForm(FlaskForm):
    """Form for creating/editing an accommodation request."""

    # Basic accommodation details
    category = SelectField(
        "Accommodation Category",
        choices=[("", "Select category")] + [(c.value, c.value.replace("_", " ").title()) for c in AccommodationCategory],
        validators=[DataRequired()],
    )
    subcategory = SelectField(
        "Subcategory",
        choices=[("", "Select subcategory")],
        validators=[DataRequired()],
    )
    description = TextAreaField(
        "Description",
        validators=[DataRequired(), Length(max=2000)],
        render_kw={"placeholder": "Describe the accommodation needed (e.g., screen reader software, adjustable desk, modified schedule)...", "rows": 4},
    )
    work_impact = TextAreaField(
        "Work Impact",
        validators=[DataRequired(), Length(max=2000)],
        render_kw={"placeholder": "How does this affect your ability to perform your job? What barriers are you experiencing?", "rows": 4},
    )

    # Timing
    needed_by = DateField(
        "Needed By",
        validators=[Optional()],
        format="%Y-%m-%d",
        render_kw={"placeholder": "When do you need this accommodation in place?"},
    )
    duration_type = SelectField(
        "Duration Type",
        choices=[("", "Select duration")] + [(d.value, d.value.replace("_", " ").title()) for d in AccommodationDuration],
        validators=[DataRequired()],
    )

    # Contact & evidence
    preferred_contact_method = StringField(
        "Preferred Contact Method",
        validators=[Optional(), Length(max=100)],
        render_kw={"placeholder": "e.g., Email, Teams, Phone (optional)"},
    )

    # Hidden fields for subject (when booking on behalf)
    subject_id = HiddenField("Subject ID")

    def validate_needed_by(self, field):
        """Ensure needed_by date is not in the past."""
        if field.data and field.data < date.today():
            raise ValidationError("Needed by date cannot be in the past")


class AccommodationActionForm(FlaskForm):
    """Base form for accommodation coordinator actions."""
    action_note = TextAreaField(
        "Notes",
        validators=[Optional()],
        render_kw={"placeholder": "Optional notes for this action", "rows": 2},
    )


class ApproveDeclineForm(AccommodationActionForm):
    """Form for approving or declining an accommodation request."""
    approval_ref = StringField(
        "Approval Reference",
        validators=[Optional(), Length(max=255)],
        render_kw={"placeholder": "e.g., ACC-2024-00123 (optional)"},
    )
    decline_reason = TextAreaField(
        "Decline Reason",
        validators=[Optional()],
        render_kw={"placeholder": "Required if declining — explain why the request cannot be accommodated", "rows": 3},
    )


class RequestInfoForm(AccommodationActionForm):
    """Form for requesting additional information."""
    info_requested = TextAreaField(
        "Information Needed",
        validators=[DataRequired()],
        render_kw={"placeholder": "What additional information is needed from the requester?", "rows": 3},
    )


class AssignForm(AccommodationActionForm):
    """Form for assigning/starting work on an approved accommodation."""
    assignee_name = StringField(
        "Assigned To",
        validators=[DataRequired(), Length(max=255)],
        render_kw={"placeholder": "Team member or vendor responsible for implementation"},
    )
    estimated_completion = DateField(
        "Estimated Completion Date",
        validators=[Optional()],
        format="%Y-%m-%d",
    )


class CompleteForm(AccommodationActionForm):
    """Form for marking accommodation as completed."""
    completion_notes = TextAreaField(
        "Completion Notes",
        validators=[Optional()],
        render_kw={"placeholder": "Summary of what was implemented, any follow-up needed", "rows": 3},
    )


class RevertForm(AccommodationActionForm):
    """Form for reverting a request to a previous status."""
    target_status = SelectField(
        "Revert To",
        choices=[
            ("", "Select target status"),
            ("applied", "Applied"),
            ("in_review", "In Review"),
            ("needs_information", "Needs Information"),
        ],
        validators=[DataRequired()],
    )


class CancelForm(AccommodationActionForm):
    """Form for cancelling a request."""
    confirm = BooleanField(
        "I confirm I want to cancel this request",
        validators=[DataRequired()],
    )