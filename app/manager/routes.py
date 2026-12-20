"""Manager dashboard blueprint routes."""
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

from app.extensions import db
from app.models.request import Request, RequestType, RequestStatus, RequestPriority
from app.models.user import User
from app.models.role_permission import Team
from app.models.interpreter import InterpreterRequestDetail
from app.models.accommodation import AccommodationRequestDetail
from app.models.issue import IssueDetail
from app.security import require_permission

bp = Blueprint("manager", __name__, url_prefix="/manager")


def _get_team_member_ids():
    """Get IDs of users in teams managed by current user."""
    from app.models.role_permission import UserRole

    team_ids = [t.id for t in db.session.query(Team.id).filter(Team.manager_id == current_user.id).all()]
    if not team_ids:
        team_ids = [tid for tid in current_user.get_managed_team_ids() if tid]
    if not team_ids:
        return []

    member_ids = db.session.query(UserRole.user_id).filter(
        UserRole.scope_id.in_(team_ids),
        UserRole.is_active.is_(True),
    ).distinct().all()
    return [m[0] for m in member_ids]


@bp.route("/")
@login_required
@require_permission("manager:view_team")
def index():
    """Manager dashboard overview."""
    member_ids = _get_team_member_ids()

    if not member_ids:
        return render_template("manager/index.html", stats={}, recent_requests=[])

    # Get stats for team members
    interpreter_count = db.session.query(Request).filter(
        Request.request_type == RequestType.INTERPRETER,
        Request.subject_id.in_(member_ids),
        Request.status.in_([RequestStatus.APPLIED, RequestStatus.IN_REVIEW])
    ).count()

    accommodation_count = db.session.query(Request).filter(
        Request.request_type == RequestType.ACCOMMODATION,
        Request.subject_id.in_(member_ids),
        Request.status.in_([RequestStatus.APPLIED, RequestStatus.IN_REVIEW, RequestStatus.NEEDS_INFORMATION])
    ).count()

    issue_count = db.session.query(Request).filter(
        Request.request_type == RequestType.ISSUE,
        Request.subject_id.in_(member_ids),
        Request.status.in_([RequestStatus.REPORTED, RequestStatus.TRIAGED])
    ).count()

    stats = {
        "interpreter_pending": interpreter_count,
        "accommodation_pending": accommodation_count,
        "issue_pending": issue_count,
        "total_pending": interpreter_count + accommodation_count + issue_count,
    }

    # Recent requests
    recent_requests = db.session.query(Request).filter(
        Request.subject_id.in_(member_ids)
    ).order_by(desc(Request.created_at)).limit(10).all()

    return render_template("manager/index.html", stats=stats, recent_requests=recent_requests)


@bp.route("/team-requests")
@login_required
@require_permission("manager:view_team")
def team_requests():
    """Paginated list of all team requests with filters."""
    member_ids = _get_team_member_ids()

    if not member_ids:
        from types import SimpleNamespace
        empty_page = SimpleNamespace(items=[], pages=0, page=1, has_prev=False, has_next=False)
        return render_template(
            "manager/team_requests.html",
            requests=empty_page,
            request_types=[(rt.value, rt.value.replace("_", " ").title()) for rt in RequestType],
            statuses=[(rs.value, rs.value.replace("_", " ").title()) for rs in RequestStatus],
            current_type=request.args.get("type"),
            current_status=request.args.get("status"),
        )

    # Get filter parameters
    request_type = request.args.get("type")
    status = request.args.get("status")
    search_q = request.args.get("q", "").strip()
    page = request.args.get("page", 1, type=int)
    per_page = 20

    query = db.session.query(Request).filter(Request.subject_id.in_(member_ids))

    if request_type:
        try:
            query = query.filter(Request.request_type == RequestType(request_type))
        except ValueError:
            pass

    if status:
        try:
            query = query.filter(Request.status == RequestStatus(status))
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

    return render_template(
        "manager/team_requests.html",
        requests=requests,
        request_types=[(rt.value, rt.value.replace("_", " ").title()) for rt in RequestType],
        statuses=[(rs.value, rs.value.replace("_", " ").title()) for rs in RequestStatus],
        current_type=request_type,
        current_status=status,
        search_q=search_q,
    )


@bp.route("/team-member/<uuid:user_id>")
@login_required
@require_permission("manager:view_team")
def team_member_detail(user_id):
    """View team member's preferences and request history."""
    member = db.session.get(User, user_id)
    if not member:
        from flask import abort
        abort(404)

    # Verify manager has access to this member
    member_ids = _get_team_member_ids()
    if member.id not in member_ids and not current_user.has_role("admin"):
        from flask import abort
        abort(403)

    # Get member's preferences
    from app.models.preference import Preference
    preferences = db.session.query(Preference).filter_by(user_id=member.id).all()

    # Get member's requests
    member_requests = db.session.query(Request).filter(
        Request.subject_id == member.id
    ).order_by(desc(Request.created_at)).all()

    return render_template(
        "manager/member_detail.html",
        member=member,
        preferences=preferences,
        requests=member_requests,
    )


@bp.route("/accommodation/<uuid:request_id>/approve", methods=["POST"])
@login_required
@require_permission("accommodation:approve_decline")
def approve_accommodation(request_id):
    """Approve an accommodation request (manager action)."""
    from app.models.accommodation import AccommodationRequestDetail
    from app.models.request import RequestEvent
    from app.security import log_audit
    from datetime import datetime, timezone

    req = db.session.get(Request, request_id)
    if not req or req.request_type != RequestType.ACCOMMODATION:
        from flask import abort
        abort(404)

    # Verify manager has access
    member_ids = _get_team_member_ids()
    if req.subject_id not in member_ids and not current_user.has_role("admin"):
        from flask import abort
        abort(403)

    if req.status != RequestStatus.IN_REVIEW:
        flash("Request must be in review to approve.", "error")
        return redirect(url_for("manager.team_requests"))

    req.status = RequestStatus.APPROVED
    detail = req.accommodation_detail
    detail.approved_at = datetime.now(timezone.utc)
    detail.approved_by_id = current_user.id

    event = RequestEvent(
        request_id=req.id,
        actor_id=current_user.id,
        from_status=RequestStatus.IN_REVIEW,
        to_status=RequestStatus.APPROVED,
        action="approve",
        note="Accommodation approved by manager",
    )
    db.session.add(event)

    log_audit("approve", "accommodation_request", req.id, new_value="approved by manager")

    db.session.commit()
    flash("Accommodation request approved.", "success")
    return redirect(url_for("manager.team_requests"))


@bp.route("/accommodation/<uuid:request_id>/decline", methods=["POST"])
@login_required
@require_permission("accommodation:approve_decline")
def decline_accommodation(request_id):
    """Decline an accommodation request (manager action)."""
    from app.models.accommodation import AccommodationRequestDetail
    from app.models.request import RequestEvent
    from app.security import log_audit
    from datetime import datetime, timezone

    req = db.session.get(Request, request_id)
    if not req or req.request_type != RequestType.ACCOMMODATION:
        from flask import abort
        abort(404)

    # Verify manager has access
    member_ids = _get_team_member_ids()
    if req.subject_id not in member_ids and not current_user.has_role("admin"):
        from flask import abort
        abort(403)

    if req.status != RequestStatus.IN_REVIEW:
        flash("Request must be in review to decline.", "error")
        return redirect(url_for("manager.team_requests"))

    decline_reason = request.form.get("decline_reason")
    if not decline_reason:
        flash("Decline reason is required.", "error")
        return redirect(url_for("manager.team_requests"))

    req.status = RequestStatus.DECLINED
    req.completed_at = datetime.now(timezone.utc)
    detail = req.accommodation_detail
    detail.decline_reason = decline_reason

    event = RequestEvent(
        request_id=req.id,
        actor_id=current_user.id,
        from_status=RequestStatus.IN_REVIEW,
        to_status=RequestStatus.DECLINED,
        action="decline",
        note=f"Accommodation declined by manager: {decline_reason}",
    )
    db.session.add(event)

    log_audit("decline", "accommodation_request", req.id, new_value=decline_reason)

    db.session.commit()
    flash("Accommodation request declined.", "success")
    return redirect(url_for("manager.team_requests"))