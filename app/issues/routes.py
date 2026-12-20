"""Issues blueprint routes."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from flask import (
    Blueprint,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_required
from sqlalchemy import desc

from app.extensions import db
from app.models.issue import IssueDetail, IssueCategory, IssueImpact, IssueVote
from app.models.request import Request, RequestType, RequestStatus, RequestPriority, RequestEvent
from app.models.user import User
from app.models.role_permission import Team
from app.security import (
    require_permission,
    require_any_permission,
    can_access_request,
    log_audit,
    _get_managed_member_ids,
)
from app.issues.forms import (
    IssueReportForm,
    TriageAssignForm,
    ResolveForm,
    ReopenForm,
    VoteForm,
    RevertForm,
)

bp = Blueprint("issues", __name__, url_prefix="/issues")


def _get_accessibility_team():
    """Get the Accessibility Team for request ownership."""
    return db.session.query(Team).filter_by(name="Accessibility Team").first()


def _generate_public_ref() -> str:
    """Generate a unique public reference like ISS-XXXX."""
    last = (
        db.session.query(Request)
        .filter(Request.public_ref.like("ISS-%"))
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
    return f"ISS-{num:04d}"


@bp.route("/")
@login_required
def index():
    """List issue reports for the current user."""
    effective_role = request.environ.get("effective_role")

    if current_user.has_role("coordinator") or current_user.has_role("admin"):
        query = db.session.query(Request).filter(Request.request_type == RequestType.ISSUE)
    elif current_user.has_role("manager"):
        team_ids = current_user.get_managed_team_ids()
        member_ids = _get_managed_member_ids(current_user)
        conds = [Request.requester_id == current_user.id, Request.subject_id == current_user.id]
        if member_ids:
            conds.append(Request.subject_id.in_(member_ids))
        if team_ids:
            conds.append(Request.owner_team_id.in_(team_ids))
        from sqlalchemy import or_
        query = db.session.query(Request).filter(
            Request.request_type == RequestType.ISSUE,
            or_(*conds),
        )
    else:
        query = db.session.query(Request).filter(
            Request.request_type == RequestType.ISSUE,
            (Request.requester_id == current_user.id) | (Request.subject_id == current_user.id),
        )

    requests = query.order_by(desc(Request.created_at)).all()

    # Compute status counts for stats cards
    from collections import Counter
    status_counts = Counter(req.status.value for req in requests)

    return render_template("issues/index.html", requests=requests, status_counts=status_counts)


@bp.route("/create", methods=["GET", "POST"])
@login_required
@require_any_permission("issue:report")
def create():
    """Create a new issue report."""
    form = IssueReportForm()

    if form.validate_on_submit():
        req = Request(
            public_ref=_generate_public_ref(),
            request_type=RequestType.ISSUE,
            requester_id=current_user.id,
            subject_id=current_user.id,
            owner_team_id=_get_accessibility_team().id if _get_accessibility_team() else None,
            status=RequestStatus.REPORTED,
            priority=RequestPriority.MEDIUM,
        )
        db.session.add(req)
        db.session.flush()

        detail = IssueDetail(
            request_id=req.id,
            category=IssueCategory(form.category.data),
            affected_system=form.affected_system.data,
            description=form.description.data,
            impact_level=IssueImpact(form.impact_level.data),
            workaround=form.workaround.data,
        )
        db.session.add(detail)

        event = RequestEvent(
            request_id=req.id,
            actor_id=current_user.id,
            from_status=None,
            to_status=RequestStatus.REPORTED,
            action="report",
            note="Issue reported by employee",
        )
        db.session.add(event)

        log_audit("create", "issue_report", req.id, new_value=req.public_ref)

        db.session.commit()
        flash(f"Issue report {req.public_ref} created successfully.", "success")
        return redirect(url_for("issues.detail", request_id=req.id))

    return render_template("issues/create.html", form=form)


@bp.route("/<uuid:request_id>")
@login_required
def detail(request_id):
    """View issue report details."""
    req = db.session.get(Request, request_id)
    if not req or req.request_type != RequestType.ISSUE:
        from flask import abort
        abort(404)

    if not can_access_request(req):
        from flask import abort
        abort(403)

    detail = req.issue_detail
    events = req.events
    comments = req.comments
    votes = req.issue_votes

    # Check if current user has voted
    user_voted = any(v.user_id == current_user.id for v in votes)

    is_coordinator = current_user.has_role("coordinator") or current_user.has_role("admin")
    is_requester = req.requester_id == current_user.id

    actions = {}

    if is_coordinator:
        if req.status == RequestStatus.REPORTED:
            actions["triage"] = True
        elif req.status == RequestStatus.TRIAGED:
            actions["assign"] = True
            actions["revert"] = True
        elif req.status == RequestStatus.ASSIGNED:
            actions["start_work"] = True
            actions["revert"] = True
        elif req.status == RequestStatus.IN_PROGRESS:
            actions["resolve"] = True
            actions["revert"] = True
        elif req.status == RequestStatus.RESOLVED:
            actions["verify"] = True
            actions["reopen"] = True
            actions["revert"] = True
        elif req.status == RequestStatus.VERIFIED:
            actions["reopen"] = True
            actions["revert"] = True

    if is_requester:
        if req.status not in [RequestStatus.VERIFIED, RequestStatus.RESOLVED]:
            actions["vote"] = True

    triage_form = TriageAssignForm()
    resolve_form = ResolveForm()
    reopen_form = ReopenForm()
    vote_form = VoteForm()
    revert_form = RevertForm()

    return render_template(
        "issues/detail.html",
        request=req,
        detail=detail,
        events=events,
        comments=comments,
        votes=votes,
        user_voted=user_voted,
        actions=actions,
        is_coordinator=is_coordinator,
        is_requester=is_requester,
        triage_form=triage_form,
        resolve_form=resolve_form,
        reopen_form=reopen_form,
        vote_form=vote_form,
        revert_form=revert_form,
    )


@bp.route("/<uuid:request_id>/triage", methods=["POST"])
@login_required
@require_permission("issue:triage")
def triage(request_id):
    """Triage an issue report."""
    req = db.session.get(Request, request_id)
    if not req or req.request_type != RequestType.ISSUE:
        from flask import abort
        abort(404)

    if req.status != RequestStatus.REPORTED:
        flash("Issue must be in 'Reported' status to triage.", "error")
        return redirect(url_for("issues.detail", request_id=request_id))

    form = TriageAssignForm()
    # Populate assignee choices
    users = db.session.query(User).filter(User.is_active.is_(True)).all()
    form.assigned_to_id.choices = [("", "Unassigned")] + [(str(u.id), u.display_name) for u in users]

    if form.validate_on_submit():
        req.status = RequestStatus.TRIAGED
        req.assignee_id = uuid.UUID(form.assigned_to_id.data) if form.assigned_to_id.data else None
        if form.priority.data:
            req.priority = RequestPriority(form.priority.data)

        event = RequestEvent(
            request_id=req.id,
            actor_id=current_user.id,
            from_status=RequestStatus.REPORTED,
            to_status=RequestStatus.TRIAGED,
            action="triage",
            note=form.action_note.data or "Issue triaged",
        )
        db.session.add(event)

        log_audit("triage", "issue_report", req.id)

        db.session.commit()
        flash("Issue triaged.", "success")
    else:
        for field, errors in form.errors.items():
            for error in errors:
                flash(f"{field}: {error}", "error")

    return redirect(url_for("issues.detail", request_id=request_id))


@bp.route("/<uuid:request_id>/assign", methods=["POST"])
@login_required
@require_permission("issue:assign")
def assign(request_id):
    """Assign issue to a team member."""
    req = db.session.get(Request, request_id)
    if not req or req.request_type != RequestType.ISSUE:
        from flask import abort
        abort(404)

    if req.status != RequestStatus.TRIAGED:
        flash("Issue must be triaged before assignment.", "error")
        return redirect(url_for("issues.detail", request_id=request_id))

    form = TriageAssignForm()
    # Populate assignee choices
    users = db.session.query(User).filter(User.is_active.is_(True)).all()
    form.assigned_to_id.choices = [("", "Unassigned")] + [(str(u.id), u.display_name) for u in users]

    if form.validate_on_submit():
        req.status = RequestStatus.ASSIGNED
        req.assignee_id = uuid.UUID(form.assigned_to_id.data) if form.assigned_to_id.data else None

        event = RequestEvent(
            request_id=req.id,
            actor_id=current_user.id,
            from_status=RequestStatus.TRIAGED,
            to_status=RequestStatus.ASSIGNED,
            action="assign",
            note=form.action_note.data or "Issue assigned",
        )
        db.session.add(event)

        log_audit("assign", "issue_report", req.id, new_value=form.assigned_to_id.data or "unassigned")

        db.session.commit()
        flash("Issue assigned.", "success")
    else:
        for field, errors in form.errors.items():
            for error in errors:
                flash(f"{field}: {error}", "error")

    return redirect(url_for("issues.detail", request_id=request_id))


@bp.route("/<uuid:request_id>/start-work", methods=["POST"])
@login_required
@require_permission("issue:resolve")
def start_work(request_id):
    """Start working on an issue."""
    req = db.session.get(Request, request_id)
    if not req or req.request_type != RequestType.ISSUE:
        from flask import abort
        abort(404)

    if req.status != RequestStatus.ASSIGNED:
        flash("Issue must be assigned to start work.", "error")
        return redirect(url_for("issues.detail", request_id=request_id))

    req.status = RequestStatus.IN_PROGRESS

    event = RequestEvent(
        request_id=req.id,
        actor_id=current_user.id,
        from_status=RequestStatus.ASSIGNED,
        to_status=RequestStatus.IN_PROGRESS,
        action="start_work",
        note="Work started on issue",
    )
    db.session.add(event)

    log_audit("start_work", "issue_report", req.id)

    db.session.commit()
    flash("Work started on issue.", "success")
    return redirect(url_for("issues.detail", request_id=request_id))


@bp.route("/<uuid:request_id>/resolve", methods=["POST"])
@login_required
@require_permission("issue:resolve")
def resolve(request_id):
    """Resolve an issue."""
    req = db.session.get(Request, request_id)
    if not req or req.request_type != RequestType.ISSUE:
        from flask import abort
        abort(404)

    if req.status != RequestStatus.IN_PROGRESS:
        flash("Issue must be in progress to resolve.", "error")
        return redirect(url_for("issues.detail", request_id=request_id))

    form = ResolveForm()
    if form.validate_on_submit():
        req.status = RequestStatus.RESOLVED
        req.completed_at = datetime.now(timezone.utc)

        detail = req.issue_detail
        detail.resolved_at = datetime.now(timezone.utc)
        detail.resolved_by_id = current_user.id
        detail.resolution = form.resolution.data
        detail.resolution_type = form.resolution_type.data

        event = RequestEvent(
            request_id=req.id,
            actor_id=current_user.id,
            from_status=RequestStatus.IN_PROGRESS,
            to_status=RequestStatus.RESOLVED,
            action="resolve",
            note=f"Issue resolved: {form.resolution.data}",
        )
        db.session.add(event)

        log_audit("resolve", "issue_report", req.id, new_value=form.resolution_type.data)

        db.session.commit()
        flash("Issue resolved.", "success")
    else:
        for field, errors in form.errors.items():
            for error in errors:
                flash(f"{field}: {error}", "error")

    return redirect(url_for("issues.detail", request_id=request_id))


@bp.route("/<uuid:request_id>/verify", methods=["POST"])
@login_required
@require_permission("issue:resolve")
def verify(request_id):
    """Verify an issue resolution."""
    req = db.session.get(Request, request_id)
    if not req or req.request_type != RequestType.ISSUE:
        from flask import abort
        abort(404)

    if req.status != RequestStatus.RESOLVED:
        flash("Issue must be resolved to verify.", "error")
        return redirect(url_for("issues.detail", request_id=request_id))

    req.status = RequestStatus.VERIFIED
    detail = req.issue_detail
    detail.verified_at = datetime.now(timezone.utc)
    detail.verified_by_id = current_user.id

    event = RequestEvent(
        request_id=req.id,
        actor_id=current_user.id,
        from_status=RequestStatus.RESOLVED,
        to_status=RequestStatus.VERIFIED,
        action="verify",
        note="Issue resolution verified",
    )
    db.session.add(event)

    log_audit("verify", "issue_report", req.id)

    db.session.commit()
    flash("Issue resolution verified.", "success")
    return redirect(url_for("issues.detail", request_id=request_id))


@bp.route("/<uuid:request_id>/reopen", methods=["POST"])
@login_required
@require_permission("issue:resolve")
def reopen(request_id):
    """Reopen a verified/resolved issue."""
    req = db.session.get(Request, request_id)
    if not req or req.request_type != RequestType.ISSUE:
        from flask import abort
        abort(404)

    if req.status not in [RequestStatus.RESOLVED, RequestStatus.VERIFIED]:
        flash("Only resolved or verified issues can be reopened.", "error")
        return redirect(url_for("issues.detail", request_id=request_id))

    form = ReopenForm()
    if form.validate_on_submit():
        old_status = req.status
        req.status = RequestStatus.REOPENED
        req.completed_at = None

        detail = req.issue_detail
        detail.resolved_at = None
        detail.resolved_by_id = None
        detail.verified_at = None
        detail.verified_by_id = None

        event = RequestEvent(
            request_id=req.id,
            actor_id=current_user.id,
            from_status=old_status,
            to_status=RequestStatus.REOPENED,
            action="reopen",
            note=f"Issue reopened: {form.reopen_reason.data}",
        )
        db.session.add(event)

        log_audit("reopen", "issue_report", req.id, old_value=old_status.value, new_value=form.reopen_reason.data)

        db.session.commit()
        flash("Issue reopened.", "success")
    else:
        for field, errors in form.errors.items():
            for error in errors:
                flash(f"{field}: {error}", "error")

    return redirect(url_for("issues.detail", request_id=request_id))


@bp.route("/<uuid:request_id>/vote", methods=["POST"])
@login_required
@require_permission("issue:vote")
def vote(request_id):
    """Add a Me-too vote."""
    req = db.session.get(Request, request_id)
    if not req or req.request_type != RequestType.ISSUE:
        from flask import abort
        abort(404)

    if req.status in [RequestStatus.VERIFIED, RequestStatus.RESOLVED]:
        flash("Cannot vote on closed issues.", "error")
        return redirect(url_for("issues.detail", request_id=request_id))

    # Check if already voted
    existing_vote = db.session.query(IssueVote).filter_by(
        issue_id=req.id, user_id=current_user.id
    ).first()
    if existing_vote:
        flash("You have already voted on this issue.", "error")
        return redirect(url_for("issues.detail", request_id=request_id))

    vote = IssueVote(
        issue_id=req.id,
        user_id=current_user.id,
    )
    db.session.add(vote)

    event = RequestEvent(
        request_id=req.id,
        actor_id=current_user.id,
        from_status=req.status,
        to_status=req.status,
        action="vote",
        note="Me-too vote added",
    )
    db.session.add(event)

    log_audit("vote", "issue_report", req.id)

    db.session.commit()
    flash("Vote added. Thank you for supporting this issue.", "success")
    return redirect(url_for("issues.detail", request_id=request_id))


@bp.route("/<uuid:request_id>/revoke-vote", methods=["POST"])
@login_required
@require_permission("issue:vote")
def revoke_vote(request_id):
    """Revoke a Me-too vote."""
    req = db.session.get(Request, request_id)
    if not req or req.request_type != RequestType.ISSUE:
        from flask import abort
        abort(404)

    vote = db.session.query(IssueVote).filter_by(
        issue_id=req.id, user_id=current_user.id
    ).first()
    if not vote:
        flash("You have not voted on this issue.", "error")
        return redirect(url_for("issues.detail", request_id=request_id))

    db.session.delete(vote)

    event = RequestEvent(
        request_id=req.id,
        actor_id=current_user.id,
        from_status=req.status,
        to_status=req.status,
        action="revoke_vote",
        note="Me-too vote removed",
    )
    db.session.add(event)

    log_audit("revoke_vote", "issue_report", req.id)

    db.session.commit()
    flash("Vote removed.", "success")
    return redirect(url_for("issues.detail", request_id=request_id))


@bp.route("/<uuid:request_id>/revert", methods=["POST"])
@login_required
@require_permission("issue:resolve")
def revert(request_id):
    """Revert an issue to a previous status."""
    req = db.session.get(Request, request_id)
    if not req or req.request_type != RequestType.ISSUE:
        from flask import abort
        abort(404)

    form = RevertForm()
    if form.validate_on_submit():
        target_status = RequestStatus(form.target_status.data)

        # Validate revert is allowed
        valid_reverts = {
            RequestStatus.TRIAGED: [RequestStatus.REPORTED],
            RequestStatus.ASSIGNED: [RequestStatus.TRIAGED, RequestStatus.REPORTED],
            RequestStatus.IN_PROGRESS: [RequestStatus.ASSIGNED, RequestStatus.TRIAGED, RequestStatus.REPORTED],
            RequestStatus.RESOLVED: [RequestStatus.IN_PROGRESS, RequestStatus.ASSIGNED, RequestStatus.TRIAGED, RequestStatus.REPORTED],
            RequestStatus.VERIFIED: [RequestStatus.RESOLVED, RequestStatus.IN_PROGRESS, RequestStatus.ASSIGNED, RequestStatus.TRIAGED, RequestStatus.REPORTED],
        }

        if req.status not in valid_reverts or target_status not in valid_reverts[req.status]:
            flash("Invalid revert transition.", "error")
            return redirect(url_for("issues.detail", request_id=request_id))

        old_status = req.status
        req.status = target_status
        req.completed_at = None

        detail = req.issue_detail
        if target_status != RequestStatus.RESOLVED and target_status != RequestStatus.VERIFIED:
            detail.resolved_at = None
            detail.resolved_by_id = None
            detail.verified_at = None
            detail.verified_by_id = None

        event = RequestEvent(
            request_id=req.id,
            actor_id=current_user.id,
            from_status=old_status,
            to_status=target_status,
            action="revert",
            note=f"Issue reverted from {old_status.value} to {target_status.value}: {form.action_note.data or 'No reason provided'}",
        )
        db.session.add(event)

        log_audit("revert", "issue_report", req.id, old_value=old_status.value, new_value=target_status.value)

        db.session.commit()
        flash(f"Issue reverted to {target_status.value}.", "success")
    else:
        for field, errors in form.errors.items():
            for error in errors:
                flash(f"{field}: {error}", "error")

    return redirect(url_for("issues.detail", request_id=request_id))