"""Forms for interpreter booking."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from flask_wtf import FlaskForm
from wtforms import (
    DateField,
    SelectField,
    StringField,
    TextAreaField,
    TimeField,
    IntegerField,
    HiddenField,
    BooleanField,
)
from wtforms.validators import DataRequired, Optional, Length, ValidationError

from app.models.interpreter import MeetingMode, MeetingCategory, SupportType, SGOffice


class InterpreterRequestForm(FlaskForm):
    """Form for creating/editing an interpreter request."""

    # Meeting basics
    sg_office = SelectField(
        "SG Office",
        choices=[("", "Select office")] + [(o.value, o.value.title()) for o in SGOffice],
        validators=[DataRequired()],
    )
    meeting_mode = SelectField(
        "Meeting Mode",
        choices=[("", "Select mode")] + [(m.value, m.value.replace("_", " ").title()) for m in MeetingMode],
        validators=[DataRequired()],
    )
    meeting_title = StringField(
        "Meeting Title",
        validators=[DataRequired(), Length(max=255)],
        render_kw={"placeholder": "e.g., Weekly Team Stand-up"},
    )
    meeting_date = DateField(
        "Meeting Date",
        validators=[DataRequired()],
        format="%Y-%m-%d",
    )
    start_time = TimeField(
        "Start Time",
        validators=[DataRequired()],
        format="%H:%M",
    )
    end_time = TimeField(
        "End Time",
        validators=[Optional()],
        format="%H:%M",
    )
    duration_minutes = IntegerField(
        "Duration (minutes)",
        validators=[Optional()],
        render_kw={"placeholder": "Auto-calculated from start/end time"},
    )
    timezone = StringField(
        "Timezone",
        default="Asia/Kolkata",
        validators=[DataRequired(), Length(max=50)],
    )
    meeting_category = SelectField(
        "Meeting Category",
        choices=[("", "Select category")] + [(c.value, c.value.replace("_", " ").title()) for c in MeetingCategory],
        validators=[DataRequired()],
    )
    support_type = SelectField(
        "Support Type",
        choices=[("", "Select support type")] + [(s.value, s.value.upper()) for s in SupportType],
        validators=[DataRequired()],
    )

    # Online meeting details
    meeting_link = StringField(
        "Meeting Link (Teams/Zoom)",
        validators=[Optional(), Length(max=500)],
        render_kw={"placeholder": "https://teams.microsoft.com/l/meetup-join/..."},
    )

    # Offline meeting details
    venue_building = StringField(
        "Venue Building",
        validators=[Optional(), Length(max=255)],
        render_kw={"placeholder": "e.g., SG Bengaluru Campus"},
    )
    venue_address = TextAreaField(
        "Venue Address",
        validators=[Optional()],
        render_kw={"placeholder": "Full address", "rows": 2},
    )
    venue_floor_room = StringField(
        "Floor/Room",
        validators=[Optional(), Length(max=100)],
        render_kw={"placeholder": "e.g., Floor 3, Room 301"},
    )
    venue_arrival_instructions = TextAreaField(
        "Arrival Instructions",
        validators=[Optional()],
        render_kw={"placeholder": "e.g., Enter via Gate B, reception will escort to Floor 3.", "rows": 2},
    )

    # Optional preparation
    agenda = TextAreaField(
        "Agenda",
        validators=[Optional()],
        render_kw={"placeholder": "Key topics to be discussed", "rows": 3},
    )
    preparation_notes = TextAreaField(
        "Preparation Notes for Interpreter",
        validators=[Optional()],
        render_kw={"placeholder": "Special terminology, participant names, etc.", "rows": 2},
    )
    preferred_interpreter_name = StringField(
        "Preferred Interpreter (optional)",
        validators=[Optional(), Length(max=255)],
        render_kw={"placeholder": "If you have a preferred interpreter from past bookings"},
    )

    # Hidden fields for subject (when booking on behalf)
    subject_id = HiddenField("Subject ID")

    def validate_meeting_date(self, field):
        """Ensure meeting date is at least 4 calendar days ahead."""
        min_date = date.today() + timedelta(days=4)
        if field.data and field.data < min_date:
            raise ValidationError(f"Meeting must be scheduled at least 4 calendar days in advance (earliest: {min_date.strftime('%Y-%m-%d')})")

    def validate_end_time(self, field):
        """Ensure end time is after start time."""
        if field.data and self.start_time.data and field.data <= self.start_time.data:
            raise ValidationError("End time must be after start time")

    def validate_duration_minutes(self, field):
        """Auto-calculate duration if not provided."""
        if not field.data and self.start_time.data and self.end_time.data:
            from datetime import datetime, time
            start = datetime.combine(date.today(), self.start_time.data)
            end = datetime.combine(date.today(), self.end_time.data)
            field.data = int((end - start).total_seconds() / 60)

    def validate(self, extra_validators=None):
        """Custom validation for online/offline specific fields."""
        if not super().validate(extra_validators):
            return False

        # Online meeting requires meeting link
        if self.meeting_mode.data == MeetingMode.ONLINE.value:
            if not self.meeting_link.data:
                self.meeting_link.errors.append("Meeting link is required for online meetings")
                return False

        # Offline meeting requires venue details
        if self.meeting_mode.data == MeetingMode.OFFLINE.value:
            if not self.venue_building.data:
                self.venue_building.errors.append("Venue building is required for offline meetings")
                return False
            if not self.venue_address.data:
                self.venue_address.errors.append("Venue address is required for offline meetings")
                return False
            if not self.venue_floor_room.data:
                self.venue_floor_room.errors.append("Floor/room is required for offline meetings")
                return False

        return True


class InterpreterActionForm(FlaskForm):
    """Base form for interpreter coordinator actions."""
    action_note = TextAreaField(
        "Notes",
        validators=[Optional()],
        render_kw={"placeholder": "Optional notes for this action", "rows": 2},
    )


class VSheshApprovalForm(InterpreterActionForm):
    """Form for recording V-Shesh approval."""
    vshesh_approval_ref = StringField(
        "V-Shesh Approval Reference",
        validators=[DataRequired(), Length(max=255)],
        render_kw={"placeholder": "e.g., VSH-2024-012345"},
    )


class SecurityApprovalForm(InterpreterActionForm):
    """Form for recording Security gate-pass approval."""
    security_approval_ref = StringField(
        "Security Approval Reference",
        validators=[DataRequired(), Length(max=255)],
        render_kw={"placeholder": "e.g., SEC-2024-00123"},
    )


class InterpreterAssignForm(InterpreterActionForm):
    """Form for assigning an interpreter."""
    assigned_interpreter_name = StringField(
        "Assigned Interpreter Name",
        validators=[DataRequired(), Length(max=255)],
        render_kw={"placeholder": "e.g., Priya S."},
    )


class RevertForm(InterpreterActionForm):
    """Form for reverting a request to a previous status."""
    target_status = SelectField(
        "Revert To",
        choices=[
            ("", "Select target status"),
            ("applied", "Applied"),
            ("submitted", "Submitted to V-Shesh"),
            ("approved", "Approved (V-Shesh)"),
            ("gate_pass_pending", "Gate Pass Pending"),
        ],
        validators=[DataRequired()],
    )


class CancelForm(InterpreterActionForm):
    """Form for cancelling a request."""
    confirm = BooleanField(
        "I confirm I want to cancel this request",
        validators=[DataRequired()],
    )


class ConfirmForm(InterpreterActionForm):
    """Form for confirming interpreter assignment."""
    confirm = BooleanField(
        "I confirm the interpreter assignment and will notify the interpreter",
        validators=[DataRequired()],
    )


class CompleteForm(InterpreterActionForm):
    """Form for marking request as completed."""
    confirm = BooleanField(
        "I confirm the meeting has concluded and the interpreter was provided",
        validators=[DataRequired()],
    )