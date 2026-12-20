"""Analytics blueprint routes."""
from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta, timezone

from flask import Blueprint, make_response, render_template, request
from flask_login import login_required
from sqlalchemy import func

from app.extensions import db
from app.models.accommodation import AccommodationRequestDetail
from app.models.interpreter import InterpreterRequestDetail
from app.models.issue import IssueDetail, IssueVote
from app.models.request import Request, RequestStatus, RequestType
from app.security import require_permission

bp = Blueprint("analytics", __name__, url_prefix="/analytics")


def _serialize_pairs(rows):
    """Convert SQLAlchemy (Enum/date/str, count) rows to JSON-safe [str, int] lists."""
    out = []
    for key, count in rows:
        if hasattr(key, "value"):
            k = str(key.value)
        elif hasattr(key, "isoformat"):
            k = key.isoformat()
        else:
            k = str(key) if key is not None else "Unknown"
        out.append([k, int(count or 0)])
    return out


def _get_date_range():
    """Get date range from query params or default to last 30 days."""
    end_date = request.args.get("end_date")
    start_date = request.args.get("start_date")

    try:
        if end_date:
            end = datetime.strptime(end_date, "%Y-%m-%d").replace(hour=23, minute=59, second=59, tzinfo=timezone.utc)
        else:
            end = datetime.now(timezone.utc)
    except ValueError:
        end = datetime.now(timezone.utc)

    try:
        if start_date:
            start = datetime.strptime(start_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        else:
            start = end - timedelta(days=30)
    except ValueError:
        start = end - timedelta(days=30)

    return start, end


@bp.route("/")
@login_required
@require_permission("analytics:view")
def index():
    """Analytics overview dashboard."""
    start, end = _get_date_range()

    type_counts = db.session.query(
        Request.request_type, func.count(Request.id)
    ).filter(Request.created_at.between(start, end)).group_by(Request.request_type).all()

    status_counts = db.session.query(
        Request.status, func.count(Request.id)
    ).filter(Request.created_at.between(start, end)).group_by(Request.status).all()

    priority_counts = db.session.query(
        Request.priority, func.count(Request.id)
    ).filter(Request.created_at.between(start, end)).group_by(Request.priority).all()

    daily_counts = db.session.query(
        func.date(Request.created_at).label("date"),
        func.count(Request.id).label("count"),
    ).filter(Request.created_at.between(start, end)).group_by(
        func.date(Request.created_at)
    ).order_by(func.date(Request.created_at)).all()

    interpreter_categories = db.session.query(
        InterpreterRequestDetail.support_type, func.count(Request.id)
    ).join(Request, Request.id == InterpreterRequestDetail.request_id).filter(
        Request.created_at.between(start, end)
    ).group_by(InterpreterRequestDetail.support_type).all()

    accommodation_categories = db.session.query(
        AccommodationRequestDetail.category, func.count(Request.id)
    ).join(Request, Request.id == AccommodationRequestDetail.request_id).filter(
        Request.created_at.between(start, end)
    ).group_by(AccommodationRequestDetail.category).all()

    issue_categories = db.session.query(
        IssueDetail.category, func.count(Request.id)
    ).join(Request, Request.id == IssueDetail.request_id).filter(
        Request.created_at.between(start, end)
    ).group_by(IssueDetail.category).all()

    avg_approve_time = db.session.query(
        func.avg(func.extract("epoch", AccommodationRequestDetail.approved_at - Request.created_at) / 3600)
    ).join(Request, Request.id == AccommodationRequestDetail.request_id).filter(
        AccommodationRequestDetail.approved_at.isnot(None),
        Request.created_at.between(start, end),
    ).scalar()

    avg_resolve_time = db.session.query(
        func.avg(func.extract("epoch", IssueDetail.resolved_at - Request.created_at) / 3600)
    ).join(Request, Request.id == IssueDetail.request_id).filter(
        IssueDetail.resolved_at.isnot(None),
        Request.created_at.between(start, end),
    ).scalar()

    return render_template(
        "analytics/index.html",
        start_date=start.strftime("%Y-%m-%d"),
        end_date=end.strftime("%Y-%m-%d"),
        type_counts=_serialize_pairs(type_counts),
        status_counts=_serialize_pairs(status_counts),
        priority_counts=_serialize_pairs(priority_counts),
        daily_counts=_serialize_pairs(daily_counts),
        interpreter_categories=_serialize_pairs(interpreter_categories),
        accommodation_categories=_serialize_pairs(accommodation_categories),
        issue_categories=_serialize_pairs(issue_categories),
        avg_approve_time=round(float(avg_approve_time), 1) if avg_approve_time is not None else None,
        avg_resolve_time=round(float(avg_resolve_time), 1) if avg_resolve_time is not None else None,
    )


@bp.route("/interpreter")
@login_required
@require_permission("analytics:view")
def interpreter_analytics():
    """Interpreter-specific analytics."""
    start, end = _get_date_range()

    status_volume = db.session.query(
        Request.status, func.count(Request.id)
    ).filter(
        Request.request_type == RequestType.INTERPRETER,
        Request.created_at.between(start, end),
    ).group_by(Request.status).all()

    support_type_volume = db.session.query(
        InterpreterRequestDetail.support_type, func.count(Request.id)
    ).join(Request, Request.id == InterpreterRequestDetail.request_id).filter(
        Request.created_at.between(start, end)
    ).group_by(InterpreterRequestDetail.support_type).all()

    office_volume = db.session.query(
        InterpreterRequestDetail.sg_office, func.count(Request.id)
    ).join(Request, Request.id == InterpreterRequestDetail.request_id).filter(
        Request.created_at.between(start, end)
    ).group_by(InterpreterRequestDetail.sg_office).all()

    # Safe lead time calculation in Python (meeting_date is Date, created_at is DateTime)
    lead_rows = db.session.query(
        InterpreterRequestDetail.meeting_date, Request.created_at
    ).join(Request, Request.id == InterpreterRequestDetail.request_id).filter(
        Request.created_at.between(start, end)
    ).all()
    lead_hours = [
        (datetime.combine(md, datetime.min.time(), tzinfo=timezone.utc) - ca).total_seconds() / 3600.0
        for md, ca in lead_rows if md and ca
    ]
    avg_lead_time = round(sum(lead_hours) / len(lead_hours), 1) if lead_hours else None

    return render_template(
        "analytics/detail.html",
        title="Interpreter Analytics",
        start_date=start.strftime("%Y-%m-%d"),
        end_date=end.strftime("%Y-%m-%d"),
        status_volume=_serialize_pairs(status_volume),
        category_volume=_serialize_pairs(support_type_volume),
        office_volume=_serialize_pairs(office_volume),
        impact_volume=[],
        avg_lead_time=avg_lead_time,
        chart_type="interpreter",
    )


@bp.route("/accommodation")
@login_required
@require_permission("analytics:view")
def accommodation_analytics():
    """Accommodation-specific analytics."""
    start, end = _get_date_range()

    status_volume = db.session.query(
        Request.status, func.count(Request.id)
    ).filter(
        Request.request_type == RequestType.ACCOMMODATION,
        Request.created_at.between(start, end),
    ).group_by(Request.status).all()

    category_volume = db.session.query(
        AccommodationRequestDetail.category, func.count(Request.id)
    ).join(Request, Request.id == AccommodationRequestDetail.request_id).filter(
        Request.created_at.between(start, end)
    ).group_by(AccommodationRequestDetail.category).all()

    total = db.session.query(func.count(Request.id)).filter(
        Request.request_type == RequestType.ACCOMMODATION,
        Request.created_at.between(start, end),
    ).scalar() or 0

    approved = db.session.query(func.count(Request.id)).filter(
        Request.request_type == RequestType.ACCOMMODATION,
        Request.status.in_([RequestStatus.APPROVED, RequestStatus.ASSIGNED, RequestStatus.IN_PROGRESS, RequestStatus.COMPLETED]),
        Request.created_at.between(start, end),
    ).scalar() or 0

    approval_rate = (approved / total * 100) if total else 0

    avg_approve_time = db.session.query(
        func.avg(func.extract("epoch", AccommodationRequestDetail.approved_at - Request.created_at) / 3600)
    ).join(Request, Request.id == AccommodationRequestDetail.request_id).filter(
        AccommodationRequestDetail.approved_at.isnot(None),
        Request.created_at.between(start, end),
    ).scalar()

    return render_template(
        "analytics/detail.html",
        title="Accommodation Analytics",
        start_date=start.strftime("%Y-%m-%d"),
        end_date=end.strftime("%Y-%m-%d"),
        status_volume=_serialize_pairs(status_volume),
        category_volume=_serialize_pairs(category_volume),
        office_volume=[],
        impact_volume=[],
        approval_rate=round(approval_rate, 1),
        avg_approve_time=round(float(avg_approve_time), 1) if avg_approve_time is not None else None,
        chart_type="accommodation",
    )


@bp.route("/issues")
@login_required
@require_permission("analytics:view")
def issue_analytics():
    """Issue-specific analytics."""
    start, end = _get_date_range()

    status_volume = db.session.query(
        Request.status, func.count(Request.id)
    ).filter(
        Request.request_type == RequestType.ISSUE,
        Request.created_at.between(start, end),
    ).group_by(Request.status).all()

    category_volume = db.session.query(
        IssueDetail.category, func.count(Request.id)
    ).join(Request, Request.id == IssueDetail.request_id).filter(
        Request.created_at.between(start, end)
    ).group_by(IssueDetail.category).all()

    impact_volume = db.session.query(
        IssueDetail.impact_level, func.count(Request.id)
    ).join(Request, Request.id == IssueDetail.request_id).filter(
        Request.created_at.between(start, end)
    ).group_by(IssueDetail.impact_level).all()

    avg_resolve_time = db.session.query(
        func.avg(func.extract("epoch", IssueDetail.resolved_at - Request.created_at) / 3600)
    ).join(Request, Request.id == IssueDetail.request_id).filter(
        IssueDetail.resolved_at.isnot(None),
        Request.created_at.between(start, end),
    ).scalar()

    total_votes = db.session.query(func.count(IssueVote.id)).join(
        Request, Request.id == IssueVote.issue_request_id
    ).filter(Request.created_at.between(start, end)).scalar() or 0

    return render_template(
        "analytics/detail.html",
        title="Issue Analytics",
        start_date=start.strftime("%Y-%m-%d"),
        end_date=end.strftime("%Y-%m-%d"),
        status_volume=_serialize_pairs(status_volume),
        category_volume=_serialize_pairs(category_volume),
        office_volume=[],
        impact_volume=_serialize_pairs(impact_volume),
        avg_resolve_time=round(float(avg_resolve_time), 1) if avg_resolve_time is not None else None,
        total_votes=total_votes,
        chart_type="issues",
    )


@bp.route("/export")
@login_required
@require_permission("analytics:view")
def export_csv():
    """Export analytics data as CSV."""
    start, end = _get_date_range()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Report Generated", datetime.now(timezone.utc).isoformat()])
    writer.writerow(["Date Range", f"{start.strftime('%Y-%m-%d')} to {end.strftime('%Y-%m-%d')}"])
    writer.writerow([])

    for heading, col, filters in [
        ("Requests by Type", Request.request_type, "Type"),
        ("Requests by Status", Request.status, "Status"),
        ("Requests by Priority", Request.priority, "Priority"),
    ]:
        writer.writerow([heading])
        writer.writerow([col_name := filters, "Count"])
        rows = db.session.query(col, func.count(Request.id)).filter(
            Request.created_at.between(start, end)
        ).group_by(col).all()
        for val, count in rows:
            writer.writerow([val.value if hasattr(val, "value") else val, count])
        writer.writerow([])

    response = make_response(output.getvalue())
    response.headers["Content-Type"] = "text/csv"
    response.headers["Content-Disposition"] = f"attachment; filename=analytics_{start.strftime('%Y%m%d')}_{end.strftime('%Y%m%d')}.csv"
    return response
