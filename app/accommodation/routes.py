"""Accommodation requests blueprint."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from flask import (
    Blueprint,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_required
from sqlalchemy import desc

from app.extensions import db
from app.models.accommodation import (
    AccommodationRequestDetail,
    AccommodationCategory,
    AccommodationDuration,
)
from app.models.request import Request, RequestType, RequestStatus, RequestPriority, RequestEvent
from app.models.user import User
from app.models.role_permission import Team
from app.security import (
    require_permission,
    require_any_permission,
    can_access_request,
    log_audit,
    _get_managed_member_ids,
    get_on_behalf_users,
)
from app.accommodation.forms import (
    AccommodationRequestForm,
    ApproveDeclineForm,
    RequestInfoForm,
    AssignForm,
    CompleteForm,
    RevertForm,
    CancelForm,
)


bp = Blueprint("accommodation", __name__, url_prefix="/accommodation")


def _get_accessibility_team():
    """Get the Accessibility Team for request ownership."""
    return db.session.query(Team).filter_by(name="Accessibility Team").first()


def _generate_public_ref() -> str:
    """Generate a unique public reference like ACC-XXXX."""
    # Find the highest existing ACC- reference
    last = (
        db.session.query(Request)
        .filter(Request.public_ref.like("ACC-%"))
        .order_by(desc(Request.public_ref))
        .first()
    )
    if last:
        try:
            num = int(last.public_ref.split("-")[1]) + 1
        except (IndexError, ValueError):
            num = 1000
    else:
        num = 1000
    return f"ACC-{num:04d}"


def _get_subcategories(category: str | None) -> list[tuple[str, str]]:
    """Get subcategories for a given category."""
    subcategory_map = {
        "communication": [
            ("sign_language", "Sign Language Interpreter"),
            ("captioning", "Real-time Captioning (CART)"),
            ("assistive_listening", "Assistive Listening Device"),
            ("video_relay", "Video Relay Service"),
            ("speech_to_text", "Speech-to-Text Software"),
            ("text_to_speech", "Text-to-Speech Software"),
            ("other_communication", "Other Communication Aid"),
        ],
        "equipment": [
            ("screen_reader", "Screen Reader (JAWS, NVDA)"),
            ("screen_magnifier", "Screen Magnifier"),
            ("braille_display", "Braille Display"),
            ("ergonomic_keyboard", "Ergonomic Keyboard/Mouse"),
            ("adjustable_desk", "Adjustable Standing Desk"),
            ("specialized_monitor", "Specialized Monitor"),
            ("voice_recognition", "Voice Recognition Software"),
            ("other_equipment", "Other Equipment"),
        ],
        "workspace": [
            ("quiet_space", "Quiet Workspace / Private Room"),
            ("lighting_adjustment", "Lighting Adjustment"),
            ("acoustics", "Acoustic Treatment"),
            ("accessible_location", "Accessible Workstation Location"),
            ("storage", "Accessible Storage"),
            ("rest_area", "Rest/Recovery Area"),
            ("other_workspace", "Other Workspace Modification"),
        ],
        "work_pattern": [
            ("flexible_hours", "Flexible Working Hours"),
            ("remote_work", "Remote / Hybrid Work Arrangement"),
            ("reduced_hours", "Reduced Hours / Part-time"),
            ("break_schedule", "Scheduled Breaks"),
            ("task_modification", "Task / Duty Modification"),
            ("job_restructuring", "Job Restructuring"),
            ("other_work_pattern", "Other Work Pattern Change"),
        ],
        "assessment_other": [
            ("workplace_assessment", "Workplace Ergonomic Assessment"),
            ("occupational_health", "Occupational Health Referral"),
            ("accessibility_audit", "Accessibility Audit"),
            ("training", "Assistive Technology Training"),
            ("policy_exception", "Policy Exception Request"),
            ("other_assessment", "Other Assessment / Support"),
        ],
    }
    if category and category in subcategory_map:
        return [("", "Select subcategory")] + subcategory_map[category]
    return [("", "Select category first")]


@bp.route("/")
@login_required
def index():
    """List accommodation requests for the current user."""
    # Build query based on user role
    effective_role = request.environ.get("effective_role")

    if current_user.has_role("coordinator") or current_user.has_role("admin"):
        # Coordinators and admins see all accommodation requests
        query = db.session.query(Request).filter(Request.request_type == RequestType.ACCOMMODATION)
    elif current_user.has_role("manager"):
        # Managers see requests for their team members (and their own)
        team_ids = current_user.get_managed_team_ids()
        member_ids = _get_managed_member_ids(current_user)
        conds = [Request.requester_id == current_user.id, Request.subject_id == current_user.id]
        if member_ids:
            conds.append(Request.subject_id.in_(member_ids))
        if team_ids:
            conds.append(Request.owner_team_id.in_(team_ids))
        from sqlalchemy import or_
        query = db.session.query(Request).filter(
            Request.request_type == RequestType.ACCOMMODATION,
            or_(*conds),
        )
    else:
        # Employees see their own requests (as requester or subject)
        query = db.session.query(Request).filter(
            Request.request_type == RequestType.ACCOMMODATION,
            (Request.requester_id == current_user.id) | (Request.subject_id == current_user.id),
        )

    requests = query.order_by(desc(Request.created_at)).all()

    # Compute status counts for stats cards
    from collections import Counter
    status_counts = Counter(req.status.value for req in requests)

    return render_template("accommodation/index.html", requests=requests, status_counts=status_counts)


@bp.route("/create", methods=["GET", "POST"])
@login_required
@require_any_permission("accommodation:submit_self", "accommodation:submit_on_behalf")
def create():
    """Create a new accommodation request."""
    form = AccommodationRequestForm()
    accessibility_team = _get_accessibility_team()

    # Pre-fill subject_id for self-booking
    if request.method == "GET" and not form.subject_id.data:
        form.subject_id.data = str(current_user.id)

    # Check if user can book on behalf of others (manager team members / buddy mentees / admin)
    can_book_on_behalf = current_user.has_permission("accommodation:submit_on_behalf")
    team_members = get_on_behalf_users(current_user) if can_book_on_behalf else []
    allowed_subject_ids = {current_user.id} | {m.id for m in team_members}

    # Populate subcategory choices based on selected category (for validation)
    category_value = form.category.data or (request.form.get("category") if request.method == "POST" else None)
    form.subcategory.choices = _get_subcategories(category_value)

    if form.validate_on_submit():
        raw_subject = form.subject_id.data or request.form.get("subject_id") or ""
        try:
            subject_uuid = uuid.UUID(raw_subject) if raw_subject else current_user.id
        except ValueError:
            subject_uuid = current_user.id
        if subject_uuid not in allowed_subject_ids:
            flash("You are not authorized to submit a request for that user.", "error")
            return render_template(
                "accommodation/create.html",
                form=form,
                can_book_on_behalf=can_book_on_behalf,
                team_members=team_members,
                subcategories={},
            )

        # Create the request
        req = Request(
            public_ref=_generate_public_ref(),
            request_type=RequestType.ACCOMMODATION,
            requester_id=current_user.id,
            subject_id=subject_uuid,
            owner_team_id=accessibility_team.id if accessibility_team else None,
            status=RequestStatus.APPLIED,
            priority=RequestPriority.MEDIUM,
            target_date=datetime.combine(form.needed_by.data, datetime.min.time(), tzinfo=timezone.utc) if form.needed_by.data else None,
        )
        db.session.add(req)
        db.session.flush()

        # Create detail record
        detail = AccommodationRequestDetail(
            request_id=req.id,
            category=AccommodationCategory(form.category.data),
            subcategory=form.subcategory.data,
            description=form.description.data,
            work_impact=form.work_impact.data,
            needed_by=form.needed_by.data,
            duration_type=AccommodationDuration(form.duration_type.data),
            preferred_contact_method=form.preferred_contact_method.data,
        )
        db.session.add(detail)

        # Log event
        event = RequestEvent(
            request_id=req.id,
            actor_id=current_user.id,
            from_status=None,
            to_status=RequestStatus.APPLIED,
            action="submit",
            note="Request submitted by employee" if req.requester_id == req.subject_id else "Request submitted on behalf of employee",
        )
        db.session.add(event)

        # Audit log
        log_audit("create", "accommodation_request", req.id, new_value=req.public_ref)

        db.session.commit()
        flash(f"Accommodation request {req.public_ref} created successfully.", "success")
        return redirect(url_for("accommodation.detail", request_id=req.id))

    return render_template(
        "accommodation/create.html",
        form=form,
        can_book_on_behalf=can_book_on_behalf,
        team_members=team_members,
        subcategories={},
    )


@bp.route("/<uuid:request_id>")
@login_required
def detail(request_id):
    """View accommodation request details."""
    req = db.session.get(Request, request_id)
    if not req or req.request_type != RequestType.ACCOMMODATION:
        from flask import abort
        abort(404)

    if not can_access_request(req):
        from flask import abort
        abort(403)

    detail = req.accommodation_detail
    events = req.events
    comments = req.comments

    # Determine available actions based on role and status
    is_coordinator = current_user.has_role("coordinator") or current_user.has_role("admin")
    is_requester = req.requester_id == current_user.id
    is_subject = req.subject_id == current_user.id

    actions = {}

    if is_coordinator:
        # Coordinator actions based on status
        if req.status == RequestStatus.APPLIED:
            actions["start_review"] = True
        elif req.status == RequestStatus.IN_REVIEW:
            actions["approve"] = True
            actions["decline"] = True
            actions["request_info"] = True
            actions["revert"] = True
        elif req.status == RequestStatus.NEEDS_INFORMATION:
            actions["re_review"] = True  # Back to In Review after info provided
            actions["revert"] = True
        elif req.status == RequestStatus.APPROVED:
            actions["assign"] = True
            actions["revert"] = True
        elif req.status == RequestStatus.ASSIGNED:
            actions["complete"] = True
            actions["revert"] = True
        elif req.status == RequestStatus.IN_PROGRESS:
            actions["complete"] = True
            actions["revert"] = True

    if is_requester or is_subject:
        # Requester can cancel if not completed
        if req.status not in [RequestStatus.COMPLETED, RequestStatus.CANCELLED, RequestStatus.DECLINED]:
            actions["cancel"] = True
        # Requester can provide info if in NEEDS_INFORMATION
        if req.status == RequestStatus.NEEDS_INFORMATION:
            actions["provide_info"] = True

    # Forms for actions
    approve_decline_form = ApproveDeclineForm()
    request_info_form = RequestInfoForm()
    assign_form = AssignForm()
    complete_form = CompleteForm()
    revert_form = RevertForm()
    cancel_form = CancelForm()

    return render_template(
        "accommodation/detail.html",
        request=req,
        detail=detail,
        events=events,
        comments=comments,
        actions=actions,
        is_coordinator=is_coordinator,
        is_requester=is_requester,
        is_subject=is_subject,
        approve_decline_form=approve_decline_form,
        request_info_form=request_info_form,
        assign_form=assign_form,
        complete_form=complete_form,
        revert_form=revert_form,
        cancel_form=cancel_form,
    )


@bp.route("/<uuid:request_id>/start-review", methods=["POST"])
@login_required
@require_permission("accommodation:approve_decline")
def start_review(request_id):
    """Move request from Applied to In Review."""
    req = db.session.get(Request, request_id)
    if not req or req.request_type != RequestType.ACCOMMODATION:
        from flask import abort
        abort(404)

    if req.status != RequestStatus.APPLIED:
        flash("Request must be in 'Applied' status to start review.", "error")
        return redirect(url_for("accommodation.detail", request_id=request_id))

    req.status = RequestStatus.IN_REVIEW
    req.assignee_id = current_user.id

    detail = req.accommodation_detail
    detail.reviewed_by_id = current_user.id
    detail.reviewed_at = datetime.now(timezone.utc)

    event = RequestEvent(
        request_id=req.id,
        actor_id=current_user.id,
        from_status=RequestStatus.APPLIED,
        to_status=RequestStatus.IN_REVIEW,
        action="start_review",
        note="Review started by accommodation coordinator",
    )
    db.session.add(event)

    log_audit("start_review", "accommodation_request", req.id)

    db.session.commit()
    flash("Review started.", "success")
    return redirect(url_for("accommodation.detail", request_id=request_id))


@bp.route("/<uuid:request_id>/approve", methods=["POST"])
@login_required
@require_permission("accommodation:approve_decline")
def approve(request_id):
    """Approve an accommodation request."""
    req = db.session.get(Request, request_id)
    if not req or req.request_type != RequestType.ACCOMMODATION:
        from flask import abort
        abort(404)

    if req.status != RequestStatus.IN_REVIEW:
        flash("Request must be in 'In Review' status to approve.", "error")
        return redirect(url_for("accommodation.detail", request_id=request_id))

    form = ApproveDeclineForm()
    if form.validate_on_submit():
        req.status = RequestStatus.APPROVED
        detail = req.accommodation_detail
        detail.approved_at = datetime.now(timezone.utc)
        detail.approved_by_id = current_user.id
        if form.approval_ref.data:
            detail.evidence_ref = form.approval_ref.data
        detail.review_notes = form.action_note.data

        event = RequestEvent(
            request_id=req.id,
            actor_id=current_user.id,
            from_status=RequestStatus.IN_REVIEW,
            to_status=RequestStatus.APPROVED,
            action="approve",
            note=f"Accommodation approved" + (f": {form.approval_ref.data}" if form.approval_ref.data else ""),
        )
        db.session.add(event)

        log_audit("approve", "accommodation_request", req.id, new_value=form.approval_ref.data or "approved")

        db.session.commit()
        flash("Accommodation request approved.", "success")
    else:
        for field, errors in form.errors.items():
            for error in errors:
                flash(f"{field}: {error}", "error")

    return redirect(url_for("accommodation.detail", request_id=request_id))


@bp.route("/<uuid:request_id>/decline", methods=["POST"])
@login_required
@require_permission("accommodation:approve_decline")
def decline(request_id):
    """Decline an accommodation request."""
    req = db.session.get(Request, request_id)
    if not req or req.request_type != RequestType.ACCOMMODATION:
        from flask import abort
        abort(404)

    if req.status != RequestStatus.IN_REVIEW:
        flash("Request must be in 'In Review' status to decline.", "error")
        return redirect(url_for("accommodation.detail", request_id=request_id))

    form = ApproveDeclineForm()
    if form.validate_on_submit():
        if not form.decline_reason.data:
            flash("Decline reason is required.", "error")
            return redirect(url_for("accommodation.detail", request_id=request_id))

        req.status = RequestStatus.DECLINED
        req.completed_at = datetime.now(timezone.utc)
        detail = req.accommodation_detail
        detail.decline_reason = form.decline_reason.data
        detail.review_notes = form.action_note.data

        event = RequestEvent(
            request_id=req.id,
            actor_id=current_user.id,
            from_status=RequestStatus.IN_REVIEW,
            to_status=RequestStatus.DECLINED,
            action="decline",
            note=f"Accommodation declined: {form.decline_reason.data}",
        )
        db.session.add(event)

        log_audit("decline", "accommodation_request", req.id, new_value=form.decline_reason.data)

        db.session.commit()
        flash("Accommodation request declined.", "success")
    else:
        for field, errors in form.errors.items():
            for error in errors:
                flash(f"{field}: {error}", "error")

    return redirect(url_for("accommodation.detail", request_id=request_id))


@bp.route("/<uuid:request_id>/request-info", methods=["POST"])
@login_required
@require_permission("accommodation:approve_decline")
def request_info(request_id):
    """Request additional information from the requester."""
    req = db.session.get(Request, request_id)
    if not req or req.request_type != RequestType.ACCOMMODATION:
        from flask import abort
        abort(404)

    if req.status != RequestStatus.IN_REVIEW:
        flash("Request must be in 'In Review' status to request information.", "error")
        return redirect(url_for("accommodation.detail", request_id=request_id))

    form = RequestInfoForm()
    if form.validate_on_submit():
        req.status = RequestStatus.NEEDS_INFORMATION
        detail = req.accommodation_detail
        detail.review_notes = form.action_note.data

        event = RequestEvent(
            request_id=req.id,
            actor_id=current_user.id,
            from_status=RequestStatus.IN_REVIEW,
            to_status=RequestStatus.NEEDS_INFORMATION,
            action="request_info",
            note=f"Additional information requested: {form.info_requested.data}",
        )
        db.session.add(event)

        log_audit("request_info", "accommodation_request", req.id, new_value=form.info_requested.data)

        db.session.commit()
        flash("Information requested from requester.", "success")
    else:
        for field, errors in form.errors.items():
            for error in errors:
                flash(f"{field}: {error}", "error")

    return redirect(url_for("accommodation.detail", request_id=request_id))


@bp.route("/<uuid:request_id>/re-review", methods=["POST"])
@login_required
@require_permission("accommodation:approve_decline")
def re_review(request_id):
    """Move request back to In Review after information provided."""
    req = db.session.get(Request, request_id)
    if not req or req.request_type != RequestType.ACCOMMODATION:
        from flask import abort
        abort(404)

    if req.status != RequestStatus.NEEDS_INFORMATION:
        flash("Request must be in 'Needs Information' status to return to review.", "error")
        return redirect(url_for("accommodation.detail", request_id=request_id))

    req.status = RequestStatus.IN_REVIEW

    event = RequestEvent(
        request_id=req.id,
        actor_id=current_user.id,
        from_status=RequestStatus.NEEDS_INFORMATION,
        to_status=RequestStatus.IN_REVIEW,
        action="re_review",
        note="Information received, review resumed",
    )
    db.session.add(event)

    log_audit("re_review", "accommodation_request", req.id)

    db.session.commit()
    flash("Review resumed.", "success")
    return redirect(url_for("accommodation.detail", request_id=request_id))


@bp.route("/<uuid:request_id>/assign", methods=["POST"])
@login_required
@require_permission("accommodation:approve_decline")
def assign(request_id):
    """Assign accommodation implementation to a team member or vendor."""
    req = db.session.get(Request, request_id)
    if not req or req.request_type != RequestType.ACCOMMODATION:
        from flask import abort
        abort(404)

    if req.status != RequestStatus.APPROVED:
        flash("Request must be approved before assignment.", "error")
        return redirect(url_for("accommodation.detail", request_id=request_id))

    form = AssignForm()
    if form.validate_on_submit():
        req.status = RequestStatus.ASSIGNED
        req.assignee_id = current_user.id  # Coordinator assigns to themselves or notes assignee

        detail = req.accommodation_detail
        detail.assignee_id = current_user.id
        detail.assigned_at = datetime.now(timezone.utc)

        event = RequestEvent(
            request_id=req.id,
            actor_id=current_user.id,
            from_status=RequestStatus.APPROVED,
            to_status=RequestStatus.ASSIGNED,
            action="assign",
            note=f"Assigned to: {form.assignee_name.data}" + (f" (est. completion: {form.estimated_completion.data})" if form.estimated_completion.data else ""),
        )
        db.session.add(event)

        log_audit("assign", "accommodation_request", req.id, new_value=form.assignee_name.data)

        db.session.commit()
        flash("Accommodation assigned for implementation.", "success")
    else:
        for field, errors in form.errors.items():
            for error in errors:
                flash(f"{field}: {error}", "error")

    return redirect(url_for("accommodation.detail", request_id=request_id))


@bp.route("/<uuid:request_id>/complete", methods=["POST"])
@login_required
@require_permission("accommodation:approve_decline")
def complete(request_id):
    """Mark accommodation as completed."""
    req = db.session.get(Request, request_id)
    if not req or req.request_type != RequestType.ACCOMMODATION:
        from flask import abort
        abort(404)

    if req.status not in [RequestStatus.ASSIGNED, RequestStatus.IN_PROGRESS]:
        flash("Request must be assigned or in progress to complete.", "error")
        return redirect(url_for("accommodation.detail", request_id=request_id))

    form = CompleteForm()
    if form.validate_on_submit():
        req.status = RequestStatus.COMPLETED
        req.completed_at = datetime.now(timezone.utc)
        detail = req.accommodation_detail
        detail.completed_at = datetime.now(timezone.utc)
        detail.completed_by_id = current_user.id

        event = RequestEvent(
            request_id=req.id,
            actor_id=current_user.id,
            from_status=req.status,
            to_status=RequestStatus.COMPLETED,
            action="complete",
            note=form.completion_notes.data or "Accommodation implementation completed",
        )
        db.session.add(event)

        log_audit("complete", "accommodation_request", req.id, new_value=form.completion_notes.data or "completed")

        db.session.commit()
        flash("Accommodation marked as completed.", "success")
    else:
        for field, errors in form.errors.items():
            for error in errors:
                flash(f"{field}: {error}", "error")

    return redirect(url_for("accommodation.detail", request_id=request_id))


@bp.route("/<uuid:request_id>/revert", methods=["POST"])
@login_required
@require_permission("accommodation:approve_decline")
def revert(request_id):
    """Revert request to a previous status."""
    req = db.session.get(Request, request_id)
    if not req or req.request_type != RequestType.ACCOMMODATION:
        from flask import abort
        abort(404)

    form = RevertForm()
    if form.validate_on_submit():
        target_status = RequestStatus(form.target_status.data)
        old_status = req.status
        req.status = target_status

        event = RequestEvent(
            request_id=req.id,
            actor_id=current_user.id,
            from_status=old_status,
            to_status=target_status,
            action="revert",
            note=form.action_note.data or f"Reverted from {old_status.value} to {target_status.value}",
        )
        db.session.add(event)

        log_audit("revert", "accommodation_request", req.id, old_value=old_status.value, new_value=target_status.value)

        db.session.commit()
        flash(f"Request reverted to {target_status.value.replace('_', ' ').title()}.", "success")
    else:
        for field, errors in form.errors.items():
            for error in errors:
                flash(f"{field}: {error}", "error")

    return redirect(url_for("accommodation.detail", request_id=request_id))


@bp.route("/<uuid:request_id>/cancel", methods=["POST"])
@login_required
@require_any_permission("accommodation:submit_self", "accommodation:submit_on_behalf")
def cancel(request_id):
    """Cancel an accommodation request."""
    req = db.session.get(Request, request_id)
    if not req or req.request_type != RequestType.ACCOMMODATION:
        from flask import abort
        abort(404)

    # Check ownership
    if req.requester_id != current_user.id and req.subject_id != current_user.id:
        if not (current_user.has_role("coordinator") or current_user.has_role("admin")):
            from flask import abort
            abort(403)

    if req.status in [RequestStatus.COMPLETED, RequestStatus.CANCELLED, RequestStatus.DECLINED]:
        flash("Cannot cancel a completed or already cancelled request.", "error")
        return redirect(url_for("accommodation.detail", request_id=request_id))

    form = CancelForm()
    if form.validate_on_submit():
        old_status = req.status
        req.status = RequestStatus.CANCELLED
        req.completed_at = datetime.now(timezone.utc)

        event = RequestEvent(
            request_id=req.id,
            actor_id=current_user.id,
            from_status=old_status,
            to_status=RequestStatus.CANCELLED,
            action="cancel",
            note=form.action_note.data or "Cancelled by requester",
        )
        db.session.add(event)

        log_audit("cancel", "accommodation_request", req.id, old_value=old_status.value, new_value="cancelled")

        db.session.commit()
        flash("Request cancelled.", "success")
    else:
        for field, errors in form.errors.items():
            for error in errors:
                flash(f"{field}: {error}", "error")

    return redirect(url_for("accommodation.detail", request_id=request_id))