"""Operations dashboard blueprint routes."""
from __future__ import annotations

from flask import (
    Blueprint,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_required
from sqlalchemy import desc, func, or_
from app.models.user import User

from app.extensions import db
from app.models.request import Request, RequestType, RequestStatus, RequestPriority
from app.models.interpreter import InterpreterRequestDetail
from app.models.accommodation import AccommodationRequestDetail
from app.models.issue import IssueDetail
from app.security import require_permission, require_any_permission

bp = Blueprint("operations", __name__, url_prefix="/operations")


@bp.route("/")
@login_required
@require_any_permission("interpreter:coordinate", "accommodation:coordinate", "issue:coordinate")
def index():
    """Operations dashboard overview with stats."""
    # Interpreter queue stats
    interpreter_stats = {
        "applied": db.session.query(Request).filter(
            Request.request_type == RequestType.INTERPRETER,
            Request.status == RequestStatus.APPLIED
        ).count(),
        "submitted": db.session.query(Request).filter(
            Request.request_type == RequestType.INTERPRETER,
            Request.status == RequestStatus.SUBMITTED
        ).count(),
        "approved": db.session.query(Request).filter(
            Request.request_type == RequestType.INTERPRETER,
            Request.status == RequestStatus.APPROVED
        ).count(),
        "gate_pass_pending": db.session.query(Request).filter(
            Request.request_type == RequestType.INTERPRETER,
            Request.status == RequestStatus.GATE_PASS_PENDING
        ).count(),
        "assigned": db.session.query(Request).filter(
            Request.request_type == RequestType.INTERPRETER,
            Request.status == RequestStatus.ASSIGNED
        ).count(),
    }

    # Accommodation queue stats
    accommodation_stats = {
        "in_review": db.session.query(Request).filter(
            Request.request_type == RequestType.ACCOMMODATION,
            Request.status == RequestStatus.IN_REVIEW
        ).count(),
        "needs_information": db.session.query(Request).filter(
            Request.request_type == RequestType.ACCOMMODATION,
            Request.status == RequestStatus.NEEDS_INFORMATION
        ).count(),
        "approved": db.session.query(Request).filter(
            Request.request_type == RequestType.ACCOMMODATION,
            Request.status == RequestStatus.APPROVED
        ).count(),
        "assigned": db.session.query(Request).filter(
            Request.request_type == RequestType.ACCOMMODATION,
            Request.status == RequestStatus.ASSIGNED
        ).count(),
    }

    # Issue queue stats
    issue_stats = {
        "reported": db.session.query(Request).filter(
            Request.request_type == RequestType.ISSUE,
            Request.status == RequestStatus.REPORTED
        ).count(),
        "triaged": db.session.query(Request).filter(
            Request.request_type == RequestType.ISSUE,
            Request.status == RequestStatus.TRIAGED
        ).count(),
        "assigned": db.session.query(Request).filter(
            Request.request_type == RequestType.ISSUE,
            Request.status == RequestStatus.ASSIGNED
        ).count(),
        "in_progress": db.session.query(Request).filter(
            Request.request_type == RequestType.ISSUE,
            Request.status == RequestStatus.IN_PROGRESS
        ).count(),
    }

    return render_template(
        "operations/index.html",
        interpreter_stats=interpreter_stats,
        accommodation_stats=accommodation_stats,
        issue_stats=issue_stats,
    )


@bp.route("/interpreter-queue")
@login_required
@require_permission("interpreter:coordinate")
def interpreter_queue():
    """Interpreter request queue with filters."""
    status_filter = request.args.get("status")
    search_q = request.args.get("q", "").strip()
    page = request.args.get("page", 1, type=int)
    per_page = 25

    query = db.session.query(Request).filter(Request.request_type == RequestType.INTERPRETER)

    if status_filter:
        try:
            query = query.filter(Request.status == RequestStatus(status_filter))
        except ValueError:
            pass
    if search_q:
        query = query.join(User, User.id == Request.subject_id).filter(
            or_(
                Request.public_ref.ilike(f"%{search_q}%"),
                User.display_name.ilike(f"%{search_q}%"),
                User.email.ilike(f"%{search_q}%"),
            )
        )

    requests = query.order_by(desc(Request.created_at)).paginate(page=page, per_page=per_page, error_out=False)

    # Status choices for interpreter
    interpreter_statuses = [
        (RequestStatus.APPLIED.value, "Applied"),
        (RequestStatus.SUBMITTED.value, "Submitted to V-Shesh"),
        (RequestStatus.APPROVED.value, "V-Shesh Approved"),
        (RequestStatus.GATE_PASS_PENDING.value, "Gate Pass Pending"),
        (RequestStatus.ASSIGNED.value, "Assigned"),
        (RequestStatus.IN_PROGRESS.value, "In Progress"),
        (RequestStatus.COMPLETED.value, "Completed"),
    ]

    return render_template(
        "operations/queue.html",
        requests=requests,
        request_type="interpreter",
        title="Interpreter Queue",
        statuses=interpreter_statuses,
        current_status=status_filter,
        search_q=search_q,
    )


@bp.route("/accommodation-queue")
@login_required
@require_permission("accommodation:coordinate")
def accommodation_queue():
    """Accommodation request queue with filters."""
    status_filter = request.args.get("status")
    search_q = request.args.get("q", "").strip()
    page = request.args.get("page", 1, type=int)
    per_page = 25

    query = db.session.query(Request).filter(Request.request_type == RequestType.ACCOMMODATION)

    if status_filter:
        try:
            query = query.filter(Request.status == RequestStatus(status_filter))
        except ValueError:
            pass
    if search_q:
        query = query.join(User, User.id == Request.subject_id).filter(
            or_(
                Request.public_ref.ilike(f"%{search_q}%"),
                User.display_name.ilike(f"%{search_q}%"),
                User.email.ilike(f"%{search_q}%"),
            )
        )

    requests = query.order_by(desc(Request.created_at)).paginate(page=page, per_page=per_page, error_out=False)

    accommodation_statuses = [
        (RequestStatus.APPLIED.value, "Applied"),
        (RequestStatus.IN_REVIEW.value, "In Review"),
        (RequestStatus.NEEDS_INFORMATION.value, "Needs Information"),
        (RequestStatus.APPROVED.value, "Approved"),
        (RequestStatus.ASSIGNED.value, "Assigned"),
        (RequestStatus.IN_PROGRESS.value, "In Progress"),
        (RequestStatus.COMPLETED.value, "Completed"),
        (RequestStatus.DECLINED.value, "Declined"),
        (RequestStatus.CANCELLED.value, "Cancelled"),
    ]

    return render_template(
        "operations/queue.html",
        requests=requests,
        request_type="accommodation",
        title="Accommodation Queue",
        statuses=accommodation_statuses,
        current_status=status_filter,
        search_q=search_q,
    )


@bp.route("/issue-queue")
@login_required
@require_permission("issue:coordinate")
def issue_queue():
    """Issue report queue with filters."""
    status_filter = request.args.get("status")
    search_q = request.args.get("q", "").strip()
    page = request.args.get("page", 1, type=int)
    per_page = 25

    query = db.session.query(Request).filter(Request.request_type == RequestType.ISSUE)

    if status_filter:
        try:
            query = query.filter(Request.status == RequestStatus(status_filter))
        except ValueError:
            pass
    if search_q:
        query = query.join(User, User.id == Request.subject_id).filter(
            or_(
                Request.public_ref.ilike(f"%{search_q}%"),
                User.display_name.ilike(f"%{search_q}%"),
                User.email.ilike(f"%{search_q}%"),
            )
        )

    requests = query.order_by(desc(Request.created_at)).paginate(page=page, per_page=per_page, error_out=False)

    issue_statuses = [
        (RequestStatus.REPORTED.value, "Reported"),
        (RequestStatus.TRIAGED.value, "Triaged"),
        (RequestStatus.ASSIGNED.value, "Assigned"),
        (RequestStatus.IN_PROGRESS.value, "In Progress"),
        (RequestStatus.RESOLVED.value, "Resolved"),
        (RequestStatus.VERIFIED.value, "Verified"),
        (RequestStatus.REOPENED.value, "Reopened"),
    ]

    return render_template(
        "operations/queue.html",
        requests=requests,
        request_type="issue",
        title="Issue Queue",
        statuses=issue_statuses,
        current_status=status_filter,
        search_q=search_q,
    )


@bp.route("/assign/<uuid:request_id>", methods=["POST"])
@login_required
@require_any_permission("interpreter:coordinate", "accommodation:coordinate", "issue:coordinate")
def assign_to_self(request_id):
    """Assign a request to current user."""
    req = db.session.get(Request, request_id)
    if not req:
        from flask import abort
        abort(404)

    # Check permission based on request type
    if req.request_type == RequestType.INTERPRETER and not current_user.has_permission("interpreter:coordinate"):
        from flask import abort
        abort(403)
    elif req.request_type == RequestType.ACCOMMODATION and not current_user.has_permission("accommodation:coordinate"):
        from flask import abort
        abort(403)
    elif req.request_type == RequestType.ISSUE and not current_user.has_permission("issue:coordinate"):
        from flask import abort
        abort(403)

    req.assignee_id = current_user.id

    if req.request_type == RequestType.INTERPRETER and req.status == RequestStatus.GATE_PASS_PENDING:
        req.status = RequestStatus.ASSIGNED
    elif req.request_type == RequestType.ACCOMMODATION and req.status == RequestStatus.APPROVED:
        req.status = RequestStatus.ASSIGNED
    elif req.request_type == RequestType.ISSUE and req.status == RequestStatus.TRIAGED:
        req.status = RequestStatus.ASSIGNED

    from app.models.request import RequestEvent
    from app.security import log_audit
    from datetime import datetime, timezone

    event = RequestEvent(
        request_id=req.id,
        actor_id=current_user.id,
        from_status=req.status,
        to_status=req.status,
        action="assign_self",
        note=f"Assigned to self by {current_user.display_name}",
    )
    db.session.add(event)

    log_audit("assign_self", f"{req.request_type.value}_request", req.id)

    db.session.commit()
    flash("Request assigned to you.", "success")

    # Redirect back to appropriate queue
    if req.request_type == RequestType.INTERPRETER:
        return redirect(url_for("operations.interpreter_queue"))
    elif req.request_type == RequestType.ACCOMMODATION:
        return redirect(url_for("operations.accommodation_queue"))
    else:
        return redirect(url_for("operations.issue_queue"))