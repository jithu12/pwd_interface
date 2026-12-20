"""Interpreter booking blueprint."""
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
from app.models.interpreter import (
    InterpreterRequestDetail,
    MeetingMode,
    MeetingCategory,
    SupportType,
    SGOffice,
)
from app.models.media import Media, VideoCategory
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
from app.interpreter.forms import (
    InterpreterRequestForm,
    VSheshApprovalForm,
    SecurityApprovalForm,
    InterpreterAssignForm,
    RevertForm,
    CancelForm,
    ConfirmForm,
    CompleteForm,
)


bp = Blueprint("interpreter", __name__, url_prefix="/interpreter")


def _get_accessibility_team():
    """Get the Accessibility Team for request ownership."""
    return db.session.query(Team).filter_by(name="Accessibility Team").first()


def _generate_public_ref() -> str:
    """Generate a unique public reference like INT-XXXX."""
    # Find the highest existing INT- reference
    last = (
        db.session.query(Request)
        .filter(Request.public_ref.like("INT-%"))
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
    return f"INT-{num:04d}"


@bp.route("/")
@login_required
def index():
    """List interpreter requests for the current user."""
    # Build query based on user role
    effective_role = request.environ.get("effective_role")  # Set by security context processor if needed

    if current_user.has_role("coordinator") or current_user.has_role("admin"):
        # Coordinators and admins see all interpreter requests
        query = db.session.query(Request).filter(Request.request_type == RequestType.INTERPRETER)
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
            Request.request_type == RequestType.INTERPRETER,
            or_(*conds),
        )
    else:
        # Employees see their own requests (as requester or subject)
        query = db.session.query(Request).filter(
            Request.request_type == RequestType.INTERPRETER,
            (Request.requester_id == current_user.id) | (Request.subject_id == current_user.id),
        )

    requests = query.order_by(desc(Request.created_at)).all()

    # Compute status counts for stats cards
    from collections import Counter
    status_counts = Counter(req.status.value for req in requests)

    return render_template("interpreter/index.html", requests=requests, status_counts=status_counts)


@bp.route("/create", methods=["GET", "POST"])
@login_required
@require_any_permission("interpreter:submit_self", "interpreter:submit_on_behalf")
def create():
    """Create a new interpreter request."""
    form = InterpreterRequestForm()
    accessibility_team = _get_accessibility_team()

    # Pre-fill subject_id for self-booking
    if request.method == "GET" and not form.subject_id.data:
        form.subject_id.data = str(current_user.id)

    # Check if user can book on behalf of others (manager team members / buddy mentees / admin)
    can_book_on_behalf = current_user.has_permission("interpreter:submit_on_behalf")
    team_members = get_on_behalf_users(current_user) if can_book_on_behalf else []
    allowed_subject_ids = {current_user.id} | {m.id for m in team_members}

    if form.validate_on_submit():
        raw_subject = form.subject_id.data or request.form.get("subject_id") or ""
        try:
            subject_uuid = uuid.UUID(raw_subject) if raw_subject else current_user.id
        except ValueError:
            subject_uuid = current_user.id
        if subject_uuid not in allowed_subject_ids:
            flash("You are not authorized to submit a request for that user.", "error")
            return render_template(
                "interpreter/create.html",
                form=form,
                can_book_on_behalf=can_book_on_behalf,
                team_members=team_members,
            )

        # Create the request
        req = Request(
            public_ref=_generate_public_ref(),
            request_type=RequestType.INTERPRETER,
            requester_id=current_user.id,
            subject_id=subject_uuid,
            owner_team_id=accessibility_team.id if accessibility_team else None,
            status=RequestStatus.APPLIED,
            priority=RequestPriority.MEDIUM,
            target_date=datetime.combine(form.meeting_date.data, form.start_time.data, tzinfo=timezone.utc),
        )
        db.session.add(req)
        db.session.flush()

        # Create detail record
        detail = InterpreterRequestDetail(
            request_id=req.id,
            sg_office=SGOffice(form.sg_office.data),
            meeting_mode=MeetingMode(form.meeting_mode.data),
            meeting_title=form.meeting_title.data,
            meeting_date=form.meeting_date.data,
            start_time=form.start_time.data,
            end_time=form.end_time.data,
            duration_minutes=form.duration_minutes.data,
            timezone=form.timezone.data,
            meeting_category=MeetingCategory(form.meeting_category.data),
            support_type=SupportType(form.support_type.data),
            meeting_link=form.meeting_link.data,
            venue_building=form.venue_building.data,
            venue_address=form.venue_address.data,
            venue_floor_room=form.venue_floor_room.data,
            venue_arrival_instructions=form.venue_arrival_instructions.data,
            agenda=form.agenda.data,
            preparation_notes=form.preparation_notes.data,
            preferred_interpreter_name=form.preferred_interpreter_name.data,
        )
        db.session.add(detail)
        db.session.flush()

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
        log_audit("create", "interpreter_request", req.id, new_value=req.public_ref)

        # Commit request first so it is always saved with status `applied`
        db.session.commit()

        # Notify coordinators visually in-app (sound-free inbox)
        from app.services.notification_service import notify_coordinators
        notify_coordinators(
            notif_type="request_submitted",
            title=f"New Interpreter Request: {req.public_ref}",
            body=f"{req.subject.display_name} requested an {detail.meeting_mode.value} interpreter for '{detail.meeting_title}' ({detail.sg_office.value.title()}).",
            request_id=req.id,
            exclude_user_id=current_user.id,
        )

        # Send internal notification email to Interpreter Coordination Team
        from app.services.email_service import send_new_interpreter_notification
        outbox, _ = send_new_interpreter_notification(req, sent_by_id=current_user.id)
        event.email_attempt_id = outbox.id
        db.session.commit()

        if outbox.status.value == "sent":
            flash(f"Interpreter request {req.public_ref} created and coordination team notified.", "success")
        else:
            flash(
                f"Interpreter request {req.public_ref} saved, but the internal notification email failed ({outbox.smtp_response}). A coordinator can resend it from the request page.",
                "warning",
            )
        return redirect(url_for("interpreter.detail", request_id=req.id))

    return render_template(
        "interpreter/create.html",
        form=form,
        can_book_on_behalf=can_book_on_behalf,
        team_members=team_members,
    )


@bp.route("/<uuid:request_id>")
@login_required
def detail(request_id):
    """View interpreter request details."""
    req = db.session.get(Request, request_id)
    if not req or req.request_type != RequestType.INTERPRETER:
        from flask import abort
        abort(404)

    if not can_access_request(req):
        from flask import abort
        abort(403)

    detail = req.interpreter_detail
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
            actions["submit_vshesh"] = True
        elif req.status == RequestStatus.SUBMITTED:
            actions["verify_vshesh"] = True
            actions["revert"] = True
        elif req.status == RequestStatus.APPROVED:
            if detail.meeting_mode == MeetingMode.OFFLINE:
                actions["send_gatepass"] = True
            else:
                actions["assign"] = True
            actions["revert"] = True
        elif req.status == RequestStatus.GATE_PASS_PENDING:
            actions["verify_security"] = True
            actions["revert"] = True
        elif req.status == RequestStatus.ASSIGNED:
            # Allow assignment if no interpreter assigned yet
            if not detail.assigned_interpreter_name:
                actions["assign"] = True
            # Allow confirming the interpreter assignment
            actions["confirm"] = True
            actions["revert"] = True
        elif req.status == RequestStatus.CONFIRMED:
            # Allow marking as completed after meeting
            actions["complete"] = True
            actions["revert"] = True
        elif req.status in [RequestStatus.APPLIED, RequestStatus.SUBMITTED, RequestStatus.APPROVED, RequestStatus.GATE_PASS_PENDING]:
            actions["revert"] = True

    if is_requester or is_subject:
        # Requester can cancel if not completed
        if req.status not in [RequestStatus.COMPLETED, RequestStatus.CANCELLED, RequestStatus.DECLINED, RequestStatus.UNFULFILLED]:
            actions["cancel"] = True

    # Forms for actions
    vshesh_form = VSheshApprovalForm()
    security_form = SecurityApprovalForm()
    assign_form = InterpreterAssignForm()
    revert_form = RevertForm()
    cancel_form = CancelForm()
    confirm_form = ConfirmForm()
    complete_form = CompleteForm()

    # Email history for authorised coordinators/admins
    email_history = []
    parse_addresses_fn = None
    if is_coordinator:
        from app.models.email_outbox import EmailOutbox
        from app.services.email_service import parse_addresses
        email_history = (
            db.session.query(EmailOutbox)
            .filter(EmailOutbox.related_request_id == req.id)
            .order_by(desc(EmailOutbox.created_at))
            .all()
        )
        parse_addresses_fn = parse_addresses

    return render_template(
        "interpreter/detail.html",
        request=req,
        detail=detail,
        events=events,
        comments=comments,
        actions=actions,
        is_coordinator=is_coordinator,
        is_requester=is_requester,
        is_subject=is_subject,
        vshesh_form=vshesh_form,
        security_form=security_form,
        assign_form=assign_form,
        revert_form=revert_form,
        cancel_form=cancel_form,
        confirm_form=confirm_form,
        complete_form=complete_form,
        email_history=email_history,
        parse_addresses=parse_addresses_fn,
    )


@bp.route("/<uuid:request_id>/submit-vshesh", methods=["POST"])
@login_required
@require_permission("interpreter:dispatch_vshesh")
def submit_vshesh(request_id):
    """Send interpreter request to V-Shesh. Only advances status on SMTP acceptance."""
    req = db.session.get(Request, request_id)
    if not req or req.request_type != RequestType.INTERPRETER:
        from flask import abort
        abort(404)

    if req.status != RequestStatus.APPLIED:
        flash("Request must be in 'Applied' status to send to V-Shesh.", "error")
        return redirect(url_for("interpreter.detail", request_id=request_id))

    from app.services.email_service import send_vshesh_request_email
    from app.models.email_outbox import EmailStatus
    interp_cfg = current_app.config["APP_CONFIG"].interpreter

    outbox, was_duplicate = send_vshesh_request_email(req, sent_by_id=current_user.id)

    if was_duplicate:
        # Already sent earlier; advance status safely without re-sending email
        req.status = RequestStatus.SUBMITTED
        req.assignee_id = current_user.id
        db.session.commit()
        flash("Duplicate email prevented: V-Shesh email was already sent. Status updated to Submitted.", "info")
        return redirect(url_for("interpreter.detail", request_id=request_id))

    if outbox.status != EmailStatus.SENT:
        # DO NOT update workflow status when email fails
        db.session.add(RequestEvent(
            request_id=req.id,
            actor_id=current_user.id,
            from_status=RequestStatus.APPLIED,
            to_status=RequestStatus.APPLIED,
            action="dispatch_vshesh_failed",
            note=f"Failed to send email to V-Shesh ({interp_cfg.vshesh_to}): {outbox.smtp_response}",
            email_attempt_id=outbox.id,
        ))
        log_audit("dispatch_vshesh_failed", "interpreter_request", req.id, new_value=outbox.smtp_response)
        db.session.commit()
        flash(
            f"Could not send email to V-Shesh ({interp_cfg.vshesh_to}): {outbox.smtp_response}. Status remains 'Applied'.",
            "error",
        )
        return redirect(url_for("interpreter.detail", request_id=request_id))

    req.status = RequestStatus.SUBMITTED
    req.assignee_id = current_user.id

    from app.services.notification_service import notify_user
    notify_user(
        req.subject_id,
        notif_type="status_changed",
        title=f"{req.public_ref} sent to V-Shesh",
        body=f"Your interpreter request '{req.interpreter_detail.meeting_title}' has been sent to V-Shesh for confirmation.",
        request_id=req.id,
    )

    event = RequestEvent(
        request_id=req.id,
        actor_id=current_user.id,
        from_status=RequestStatus.APPLIED,
        to_status=RequestStatus.SUBMITTED,
        action="dispatch_vshesh",
        note=f"Sent to V-Shesh ({interp_cfg.vshesh_to})",
        email_attempt_id=outbox.id,
    )
    db.session.add(event)
    log_audit("dispatch_vshesh", "interpreter_request", req.id, new_value=interp_cfg.vshesh_to)
    db.session.commit()
    flash(f"Request sent to V-Shesh ({interp_cfg.vshesh_to}). Status updated to Submitted.", "success")
    return redirect(url_for("interpreter.detail", request_id=request_id))


@bp.route("/<uuid:request_id>/verify-vshesh", methods=["POST"])
@login_required
@require_permission("interpreter:verify_vshesh_approval")
def verify_vshesh(request_id):
    """Record V-Shesh approval."""
    req = db.session.get(Request, request_id)
    if not req or req.request_type != RequestType.INTERPRETER:
        from flask import abort
        abort(404)

    if req.status != RequestStatus.SUBMITTED:
        flash("Request must be in 'Submitted' status to verify V-Shesh approval.", "error")
        return redirect(url_for("interpreter.detail", request_id=request_id))

    form = VSheshApprovalForm()
    if form.validate_on_submit():
        req.status = RequestStatus.APPROVED
        detail = req.interpreter_detail
        detail.vshesh_approval_ref = form.vshesh_approval_ref.data
        detail.vshesh_approved_at = datetime.now(timezone.utc)
        detail.vshesh_approved_by_id = current_user.id

        from app.services.notification_service import notify_user
        notify_user(
            req.subject_id,
            notif_type="status_changed",
            title=f"{req.public_ref} approved by V-Shesh",
            body=f"V-Shesh approved your request '{detail.meeting_title}' (Ref: {form.vshesh_approval_ref.data}).",
            request_id=req.id,
        )

        event = RequestEvent(
            request_id=req.id,
            actor_id=current_user.id,
            from_status=RequestStatus.SUBMITTED,
            to_status=RequestStatus.APPROVED,
            action="verify_vshesh_approval",
            note=f"V-Shesh approval confirmed: {form.vshesh_approval_ref.data}",
        )
        db.session.add(event)

        log_audit("verify_vshesh_approval", "interpreter_request", req.id, new_value=form.vshesh_approval_ref.data)

        db.session.commit()
        flash("V-Shesh approval recorded.", "success")
    else:
        for field, errors in form.errors.items():
            for error in errors:
                flash(f"{field}: {error}", "error")

    return redirect(url_for("interpreter.detail", request_id=request_id))


@bp.route("/<uuid:request_id>/send-gatepass", methods=["POST"])
@login_required
@require_permission("interpreter:send_security_gatepass")
def send_gatepass(request_id):
    """Send security gate-pass request for offline meeting."""
    req = db.session.get(Request, request_id)
    if not req or req.request_type != RequestType.INTERPRETER:
        from flask import abort
        abort(404)

    if req.status != RequestStatus.APPROVED:
        flash("Request must be V-Shesh approved first.", "error")
        return redirect(url_for("interpreter.detail", request_id=request_id))

    detail = req.interpreter_detail
    if detail.meeting_mode != MeetingMode.OFFLINE:
        flash("Gate-pass is only required for offline meetings.", "error")
        return redirect(url_for("interpreter.detail", request_id=request_id))

    from app.services.email_service import get_security_email_for_office, send_gatepass_request_email
    from app.models.email_outbox import EmailStatus
    office_key = detail.sg_office.value
    security_to = get_security_email_for_office(office_key)

    outbox, was_duplicate = send_gatepass_request_email(req, sent_by_id=current_user.id)

    if was_duplicate:
        req.status = RequestStatus.GATE_PASS_PENDING
        db.session.commit()
        flash("Duplicate email prevented: Gate-pass email was already sent. Status updated to Gate Pass Pending.", "info")
        return redirect(url_for("interpreter.detail", request_id=request_id))

    if outbox.status != EmailStatus.SENT:
        # DO NOT update workflow status when email fails
        db.session.add(RequestEvent(
            request_id=req.id,
            actor_id=current_user.id,
            from_status=RequestStatus.APPROVED,
            to_status=RequestStatus.APPROVED,
            action="send_security_gatepass_failed",
            note=f"Failed to send gate-pass email to Security {office_key.title()} ({security_to}): {outbox.smtp_response}",
            email_attempt_id=outbox.id,
        ))
        log_audit("send_security_gatepass_failed", "interpreter_request", req.id, new_value=outbox.smtp_response)
        db.session.commit()
        flash(
            f"Could not send gate-pass email to Security {office_key.title()} ({security_to}): {outbox.smtp_response}. Status remains 'Approved'.",
            "error",
        )
        return redirect(url_for("interpreter.detail", request_id=request_id))

    req.status = RequestStatus.GATE_PASS_PENDING

    event = RequestEvent(
        request_id=req.id,
        actor_id=current_user.id,
        from_status=RequestStatus.APPROVED,
        to_status=RequestStatus.GATE_PASS_PENDING,
        action="send_security_gatepass",
        note=f"Gate-pass email sent to Security {office_key.title()} ({security_to})",
        email_attempt_id=outbox.id,
    )
    db.session.add(event)
    log_audit("send_security_gatepass", "interpreter_request", req.id, new_value=security_to)
    db.session.commit()
    flash(f"Gate-pass request sent to Security {office_key.title()} ({security_to}). Status updated to Gate Pass Pending.", "success")
    return redirect(url_for("interpreter.detail", request_id=request_id))


@bp.route("/<uuid:request_id>/emails/<uuid:email_id>/resend", methods=["POST"])
@login_required
@require_permission("interpreter:coordinate")
def resend_email(request_id, email_id):
    """Allow authorised coordinators to resend an email for an interpreter request."""
    from app.models.email_outbox import EmailOutbox, EmailStatus
    from app.services.email_service import send_outbox_email

    req = db.session.get(Request, request_id)
    if not req or req.request_type != RequestType.INTERPRETER:
        from flask import abort
        abort(404)

    outbox = db.session.get(EmailOutbox, email_id)
    if not outbox or outbox.related_request_id != req.id:
        from flask import abort
        abort(404)

    ok = send_outbox_email(outbox)
    old_status = req.status
    new_status = req.status
    if ok:
        # Advance status if this resend resolves a previously failed required workflow email
        if outbox.template_name == "vshesh_dispatch" and req.status == RequestStatus.APPLIED:
            req.status = RequestStatus.SUBMITTED
            req.assignee_id = current_user.id
            new_status = req.status
        elif outbox.template_name.startswith("security_gatepass_") and req.status == RequestStatus.APPROVED and req.interpreter_detail.meeting_mode == MeetingMode.OFFLINE:
            req.status = RequestStatus.GATE_PASS_PENDING
            new_status = req.status

    db.session.add(RequestEvent(
        request_id=req.id,
        actor_id=current_user.id,
        from_status=old_status,
        to_status=new_status,
        action="email_resend",
        note=f"Resent email '{outbox.template_name}' ({outbox.status.value})",
        email_attempt_id=outbox.id,
    ))
    log_audit("email_resend", "email_outbox", outbox.id, new_value=outbox.status.value)
    db.session.commit()

    if ok:
        flash(f"Email resent successfully ({outbox.subject}).", "success")
    else:
        flash(f"Email resend failed: {outbox.smtp_response}", "error")
    return redirect(url_for("interpreter.detail", request_id=request_id))


@bp.route("/<uuid:request_id>/verify-security", methods=["POST"])
@login_required
@require_permission("interpreter:verify_security_approval")
def verify_security(request_id):
    """Record Security approval for gate-pass."""
    req = db.session.get(Request, request_id)
    if not req or req.request_type != RequestType.INTERPRETER:
        from flask import abort
        abort(404)

    if req.status != RequestStatus.GATE_PASS_PENDING:
        flash("Request must be in 'Gate Pass Pending' status.", "error")
        return redirect(url_for("interpreter.detail", request_id=request_id))

    form = SecurityApprovalForm()
    if form.validate_on_submit():
        req.status = RequestStatus.ASSIGNED
        detail = req.interpreter_detail
        detail.security_approval_ref = form.security_approval_ref.data
        detail.security_approved_at = datetime.now(timezone.utc)
        detail.security_approved_by_id = current_user.id

        event = RequestEvent(
            request_id=req.id,
            actor_id=current_user.id,
            from_status=RequestStatus.GATE_PASS_PENDING,
            to_status=RequestStatus.ASSIGNED,
            action="verify_security_approval",
            note=f"Security approval confirmed: {form.security_approval_ref.data}",
        )
        db.session.add(event)

        log_audit("verify_security_approval", "interpreter_request", req.id, new_value=form.security_approval_ref.data)

        db.session.commit()
        flash("Security approval recorded. Request is now assigned.", "success")
    else:
        for field, errors in form.errors.items():
            for error in errors:
                flash(f"{field}: {error}", "error")

    return redirect(url_for("interpreter.detail", request_id=request_id))


@bp.route("/<uuid:request_id>/assign", methods=["POST"])
@login_required
@require_permission("interpreter:assign")
def assign_interpreter(request_id):
    """Assign an interpreter to the request."""
    req = db.session.get(Request, request_id)
    if not req or req.request_type != RequestType.INTERPRETER:
        from flask import abort
        abort(404)

    detail = req.interpreter_detail
    if detail.meeting_mode == MeetingMode.OFFLINE and req.status == RequestStatus.APPROVED:
        flash("Offline requests require a Security gate-pass before assignment.", "error")
        return redirect(url_for("interpreter.detail", request_id=request_id))

    if req.status not in [RequestStatus.APPROVED, RequestStatus.GATE_PASS_PENDING, RequestStatus.ASSIGNED]:
        flash("Request must be approved (and security cleared if offline) before assignment.", "error")
        return redirect(url_for("interpreter.detail", request_id=request_id))

    form = InterpreterAssignForm()
    if form.validate_on_submit():
        old_status = req.status
        req.status = RequestStatus.ASSIGNED
        detail.assigned_at = datetime.now(timezone.utc)
        detail.assigned_interpreter_name = form.assigned_interpreter_name.data

        from app.services.notification_service import notify_user
        notify_user(
            req.subject_id,
            notif_type="status_changed",
            title=f"Interpreter assigned for {req.public_ref}",
            body=f"{form.assigned_interpreter_name.data} has been assigned to your meeting '{detail.meeting_title}'.",
            request_id=req.id,
        )

        event = RequestEvent(
            request_id=req.id,
            actor_id=current_user.id,
            from_status=old_status,
            to_status=RequestStatus.ASSIGNED,
            action="assign",
            note=f"Interpreter {form.assigned_interpreter_name.data} assigned",
        )
        db.session.add(event)

        log_audit("assign_interpreter", "interpreter_request", req.id, new_value=form.assigned_interpreter_name.data)

        db.session.commit()
        flash("Interpreter assigned.", "success")
    else:
        for field, errors in form.errors.items():
            for error in errors:
                flash(f"{field}: {error}", "error")

    return redirect(url_for("interpreter.detail", request_id=request_id))


@bp.route("/<uuid:request_id>/revert", methods=["POST"])
@login_required
@require_permission("interpreter:revert")
def revert(request_id):
    """Revert request to a previous status."""
    req = db.session.get(Request, request_id)
    if not req or req.request_type != RequestType.INTERPRETER:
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

        log_audit("revert", "interpreter_request", req.id, old_value=old_status.value, new_value=target_status.value)

        db.session.commit()
        flash(f"Request reverted to {target_status.value.replace('_', ' ').title()}.", "success")
    else:
        for field, errors in form.errors.items():
            for error in errors:
                flash(f"{field}: {error}", "error")

    return redirect(url_for("interpreter.detail", request_id=request_id))


@bp.route("/<uuid:request_id>/cancel", methods=["POST"])
@login_required
@require_any_permission("interpreter:submit_self", "interpreter:submit_on_behalf")
def cancel(request_id):
    """Cancel an interpreter request."""
    req = db.session.get(Request, request_id)
    if not req or req.request_type != RequestType.INTERPRETER:
        from flask import abort
        abort(404)

    # Check ownership
    if req.requester_id != current_user.id and req.subject_id != current_user.id:
        if not (current_user.has_role("coordinator") or current_user.has_role("admin")):
            from flask import abort
            abort(403)

    if req.status in [RequestStatus.COMPLETED, RequestStatus.CANCELLED, RequestStatus.DECLINED, RequestStatus.UNFULFILLED]:
        flash("Cannot cancel a completed or already cancelled request.", "error")
        return redirect(url_for("interpreter.detail", request_id=request_id))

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

        log_audit("cancel", "interpreter_request", req.id, old_value=old_status.value, new_value="cancelled")

        db.session.commit()
        flash("Request cancelled.", "success")
    else:
        for field, errors in form.errors.items():
            for error in errors:
                flash(f"{field}: {error}", "error")

    return redirect(url_for("interpreter.detail", request_id=request_id))


@bp.route("/<uuid:request_id>/confirm", methods=["POST"])
@login_required
@require_permission("interpreter:assign")
def confirm(request_id):
    """Confirm interpreter assignment."""
    req = db.session.get(Request, request_id)
    if not req or req.request_type != RequestType.INTERPRETER:
        from flask import abort
        abort(404)

    if req.status != RequestStatus.ASSIGNED:
        flash("Request must be in 'Assigned' status to confirm.", "error")
        return redirect(url_for("interpreter.detail", request_id=request_id))

    form = ConfirmForm()
    if form.validate_on_submit():
        req.status = RequestStatus.CONFIRMED
        detail = req.interpreter_detail

        event = RequestEvent(
            request_id=req.id,
            actor_id=current_user.id,
            from_status=RequestStatus.ASSIGNED,
            to_status=RequestStatus.CONFIRMED,
            action="confirm",
            note=f"Interpreter assignment confirmed: {detail.assigned_interpreter_name}",
        )
        db.session.add(event)

        log_audit("confirm_interpreter", "interpreter_request", req.id, new_value=detail.assigned_interpreter_name)

        db.session.commit()
        flash("Interpreter assignment confirmed.", "success")
    else:
        for field, errors in form.errors.items():
            for error in errors:
                flash(f"{field}: {error}", "error")

    return redirect(url_for("interpreter.detail", request_id=request_id))


@bp.route("/<uuid:request_id>/complete", methods=["POST"])
@login_required
@require_permission("interpreter:assign")
def complete(request_id):
    """Mark interpreter request as completed."""
    req = db.session.get(Request, request_id)
    if not req or req.request_type != RequestType.INTERPRETER:
        from flask import abort
        abort(404)

    if req.status != RequestStatus.CONFIRMED:
        flash("Request must be in 'Confirmed' status to complete.", "error")
        return redirect(url_for("interpreter.detail", request_id=request_id))

    form = CompleteForm()
    if form.validate_on_submit():
        req.status = RequestStatus.COMPLETED
        req.completed_at = datetime.now(timezone.utc)
        detail = req.interpreter_detail

        event = RequestEvent(
            request_id=req.id,
            actor_id=current_user.id,
            from_status=RequestStatus.CONFIRMED,
            to_status=RequestStatus.COMPLETED,
            action="complete",
            note="Interpreter meeting completed successfully",
        )
        db.session.add(event)

        log_audit("complete", "interpreter_request", req.id)

        db.session.commit()
        flash("Request marked as completed.", "success")
    else:
        for field, errors in form.errors.items():
            for error in errors:
                flash(f"{field}: {error}", "error")

    return redirect(url_for("interpreter.detail", request_id=request_id))


@bp.route("/videos")
@login_required
def videos():
    """Interpreter / V-Shesh videos page."""
    # Get published interpreter videos
    videos = db.session.query(Media).filter_by(
        video_category=VideoCategory.INTERPRETER,
        is_published=True
    ).order_by(Media.uploaded_at.desc()).all()

    return render_template(
        "interpreter/videos.html",
        videos=videos,
    )