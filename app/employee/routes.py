"""Employee routes: home dashboard, request lists."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from uuid import UUID

from flask import render_template, request
from flask_login import current_user, login_required

from app.employee import bp
from app.extensions import db
from app.models.request import Request, RequestStatus, RequestType
from app.models.preference import Preference, PreferenceVisibility
from app.models.content import Guide
from app.security import can_access_request, log_audit


@bp.route("/")
@bp.route("/home")
@login_required
def home():
    """Role-aware home dashboard."""
    open_statuses = [
        RequestStatus.APPLIED,
        RequestStatus.SUBMITTED,
        RequestStatus.IN_REVIEW,
        RequestStatus.NEEDS_INFORMATION,
        RequestStatus.APPROVED,
        RequestStatus.GATE_PASS_PENDING,
        RequestStatus.ASSIGNED,
        RequestStatus.CONFIRMED,
        RequestStatus.IN_PROGRESS,
        RequestStatus.REPORTED,
        RequestStatus.TRIAGED,
        RequestStatus.RESOLVED,
    ]

    can_submit_interp = current_user.has_permission("interpreter:submit_self") or current_user.has_permission("interpreter:submit_on_behalf")
    can_submit_accom = current_user.has_permission("accommodation:submit_self") or current_user.has_permission("accommodation:submit_on_behalf")
    can_report_issue = current_user.has_permission("issue:report")
    can_manage_pref = current_user.has_permission("preference:manage_own")
    can_coord_interp = current_user.has_permission("interpreter:coordinate")
    can_coord_accom = current_user.has_permission("accommodation:coordinate")
    can_coord_issue = current_user.has_permission("issue:coordinate")
    can_manage_team = current_user.has_permission("manager:view_team")
    can_manage_content = current_user.has_permission("content:manage")
    can_view_media = current_user.has_permission("media:view")
    can_upload_media = current_user.has_permission("media:upload")
    can_admin = current_user.has_permission("admin:view")
    can_view_analytics = current_user.has_permission("analytics:view")

    has_personal_requests = can_submit_interp or can_submit_accom or can_report_issue

    my_requests = []
    upcoming_meetings = []
    my_preferences = []

    if has_personal_requests:
        my_requests = (
            db.session.query(Request)
            .filter(
                Request.subject_id == current_user.id,
                Request.status.in_(open_statuses),
            )
            .order_by(Request.created_at.desc())
            .limit(10)
            .all()
        )

        from app.models.interpreter import InterpreterRequestDetail
        interpreter_requests = (
            db.session.query(Request)
            .join(Request.interpreter_detail)
            .filter(
                Request.subject_id == current_user.id,
                Request.request_type == RequestType.INTERPRETER,
                Request.status.in_([RequestStatus.APPROVED, RequestStatus.ASSIGNED, RequestStatus.CONFIRMED]),
                InterpreterRequestDetail.meeting_date >= date.today(),
            )
            .order_by(InterpreterRequestDetail.meeting_date, InterpreterRequestDetail.start_time)
            .limit(5)
            .all()
        )
        for req in interpreter_requests:
            upcoming_meetings.append({
                "request": req,
                "detail": req.interpreter_detail,
            })

    if can_manage_pref:
        my_preferences = (
            db.session.query(Preference)
            .filter(Preference.user_id == current_user.id)
            .order_by(Preference.category, Preference.option_key)
            .all()
        )

    # Published guides/announcements
    guides = (
        db.session.query(Guide)
        .filter(Guide.is_published.is_(True))
        .order_by(Guide.category, Guide.title)
        .limit(6)
        .all()
    )

    # Role-specific workspace counts
    role_stats: dict[str, int] = {}
    team_open_requests_list = []
    if can_coord_interp:
        role_stats["interpreter_open"] = (
            db.session.query(Request)
            .filter(Request.request_type == RequestType.INTERPRETER, Request.status.in_(open_statuses))
            .count()
        )
    if can_coord_accom:
        role_stats["accommodation_open"] = (
            db.session.query(Request)
            .filter(Request.request_type == RequestType.ACCOMMODATION, Request.status.in_(open_statuses))
            .count()
        )
    if can_coord_issue:
        role_stats["issues_open"] = (
            db.session.query(Request)
            .filter(Request.request_type == RequestType.ISSUE, Request.status.in_(open_statuses))
            .count()
        )
    if can_manage_team:
        from app.security import _get_managed_member_ids
        direct_member_ids = [mid for mid in _get_managed_member_ids(current_user) if mid != current_user.id]
        role_stats["team_members"] = len(direct_member_ids)
        if direct_member_ids:
            team_open_requests_list = (
                db.session.query(Request)
                .filter(Request.subject_id.in_(direct_member_ids), Request.status.in_(open_statuses))
                .order_by(Request.created_at.desc())
                .limit(10)
                .all()
            )
            role_stats["team_open_requests"] = (
                db.session.query(Request)
                .filter(Request.subject_id.in_(direct_member_ids), Request.status.in_(open_statuses))
                .count()
            )
        else:
            role_stats["team_open_requests"] = 0
    if can_manage_content:
        from app.models.blog import BlogPost
        from app.models.content import PhraseTemplate
        role_stats["blog_posts"] = db.session.query(BlogPost).count()
        role_stats["phrases"] = db.session.query(PhraseTemplate).count()
        role_stats["guides_total"] = db.session.query(Guide).count()
    if can_view_media:
        from app.models.media import Media
        role_stats["media_count"] = db.session.query(Media).count()
    if can_admin:
        from app.models.user import User
        role_stats["active_users"] = db.session.query(User).filter(User.is_active.is_(True)).count()

    log_audit("dashboard_view", "home", resource_id=current_user.id)

    return render_template(
        "employee/home.html",
        my_requests=my_requests,
        team_open_requests=team_open_requests_list,
        upcoming_meetings=upcoming_meetings,
        my_preferences=my_preferences,
        guides=guides,
        role_stats=role_stats,
        can_submit_interp=can_submit_interp,
        can_submit_accom=can_submit_accom,
        can_report_issue=can_report_issue,
        can_manage_pref=can_manage_pref,
        has_personal_requests=has_personal_requests,
        can_coord_interp=can_coord_interp,
        can_coord_accom=can_coord_accom,
        can_coord_issue=can_coord_issue,
        can_manage_team=can_manage_team,
        can_manage_content=can_manage_content,
        can_view_media=can_view_media,
        can_upload_media=can_upload_media,
        can_admin=can_admin,
        can_view_analytics=can_view_analytics,
    )


@bp.route("/requests")
@login_required
def my_requests():
    """List all my requests with filters."""
    status_filter = request.args.get("status")
    type_filter = request.args.get("type")

    query = db.session.query(Request).filter(Request.subject_id == current_user.id)

    if status_filter:
        try:
            query = query.filter(Request.status == RequestStatus(status_filter.lower()))
        except ValueError:
            pass

    if type_filter:
        try:
            query = query.filter(Request.request_type == RequestType(type_filter.lower()))
        except ValueError:
            pass

    requests = query.order_by(Request.created_at.desc()).all()

    return render_template(
        "employee/requests.html",
        requests=requests,
        status_filter=status_filter,
        type_filter=type_filter,
    )


@bp.route("/requests/<uuid:request_id>")
@login_required
def request_detail(request_id: UUID):
    """View a single request with timeline."""
    req = db.session.get(Request, request_id)
    if not req or not can_access_request(req):
        from flask import abort
        abort(404)

    # Load type-specific detail
    detail = None
    if req.request_type.value == "interpreter":
        detail = req.interpreter_detail
    elif req.request_type.value == "accommodation":
        detail = req.accommodation_detail
    elif req.request_type.value == "issue":
        detail = req.issue_detail

    # Comments visible to employee
    comments = [c for c in req.comments if c.visibility == "employee"]

    log_audit("request_view", "request", resource_id=request_id)

    return render_template(
        "employee/request_detail.html",
        request=req,
        detail=detail,
        comments=comments,
    )


@bp.route("/about")
@login_required
def about():
    """About Accessibility Hub — author credits, Deaf & HoH features, and keyboard shortcuts."""
    return render_template("employee/about.html")


@bp.route("/notifications")
@login_required
def notifications():
    """In-app visual notifications inbox for the current user."""
    from app.models.content import Notification

    filter_mode = request.args.get("filter", "all").strip().lower()
    base_q = db.session.query(Notification).filter(Notification.user_id == current_user.id)
    total_count = base_q.count()
    unread_count = base_q.filter(Notification.read_at.is_(None)).count()

    query = base_q
    if filter_mode == "unread":
        query = query.filter(Notification.read_at.is_(None))
    items = query.order_by(Notification.created_at.desc()).limit(100).all()

    return render_template(
        "employee/notifications.html",
        notifications=items,
        total_count=total_count,
        unread_count=unread_count,
        filter_mode=filter_mode,
    )


@bp.route("/notifications/<uuid:notif_id>/read", methods=["POST"])
@login_required
def mark_notification_read(notif_id: UUID):
    """Mark a single notification as read."""
    from flask import abort, flash, redirect, url_for
    from app.models.content import Notification

    notif = db.session.get(Notification, notif_id)
    if not notif or notif.user_id != current_user.id:
        abort(404)
    if not notif.read_at:
        notif.read_at = datetime.now(timezone.utc)
        db.session.commit()
    flash("Notification marked as read.", "success")
    return redirect(url_for("employee.notifications"))


@bp.route("/notifications/read-all", methods=["POST"])
@login_required
def mark_all_notifications_read():
    """Mark all unread notifications for the current user as read."""
    from flask import flash, redirect, url_for
    from app.models.content import Notification

    now = datetime.now(timezone.utc)
    db.session.query(Notification).filter(
        Notification.user_id == current_user.id,
        Notification.read_at.is_(None),
    ).update({"read_at": now}, synchronize_session=False)
    db.session.commit()
    flash("All notifications marked as read.", "success")
    return redirect(url_for("employee.notifications"))