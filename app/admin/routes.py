"""Admin blueprint routes — aligned with UUID SQLAlchemy models."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import desc, func, or_

from app.extensions import db
from app.models.audit import AuditLog
from app.models.email_outbox import EmailOutbox, EmailStatus
from app.models.request import Request, RequestStatus
from app.models.role_permission import Permission, Role, Team, UserRole
from app.models.user import User
from app.security import log_audit, require_permission

bp = Blueprint("admin", __name__, url_prefix="/admin")


def _parse_uuid(raw: str | None) -> uuid.UUID | None:
    if not raw:
        return None
    try:
        return uuid.UUID(str(raw))
    except (ValueError, TypeError):
        return None


# ============================================================
# Dashboard
# ============================================================
@bp.route("/")
@login_required
@require_permission("admin:view")
def index():
    """Admin dashboard overview."""
    total_users = db.session.query(func.count(User.id)).scalar() or 0
    active_users = db.session.query(func.count(User.id)).filter(User.is_active.is_(True)).scalar() or 0
    total_teams = db.session.query(func.count(Team.id)).scalar() or 0
    total_roles = db.session.query(func.count(Role.id)).scalar() or 0

    recent_audits = db.session.query(AuditLog).order_by(desc(AuditLog.created_at)).limit(10).all()
    pending_emails = db.session.query(EmailOutbox).filter(
        EmailOutbox.status == EmailStatus.PENDING
    ).order_by(desc(EmailOutbox.created_at)).limit(10).all()

    total_requests = db.session.query(func.count(Request.id)).scalar() or 0
    open_requests = db.session.query(func.count(Request.id)).filter(
        Request.status.in_([
            RequestStatus.APPLIED,
            RequestStatus.SUBMITTED,
            RequestStatus.IN_REVIEW,
            RequestStatus.NEEDS_INFORMATION,
            RequestStatus.APPROVED,
            RequestStatus.GATE_PASS_PENDING,
            RequestStatus.ASSIGNED,
            RequestStatus.IN_PROGRESS,
            RequestStatus.REPORTED,
            RequestStatus.TRIAGED,
        ])
    ).scalar() or 0

    return render_template(
        "admin/index.html",
        total_users=total_users,
        active_users=active_users,
        total_teams=total_teams,
        total_roles=total_roles,
        total_requests=total_requests,
        open_requests=open_requests,
        recent_audits=recent_audits,
        pending_emails=pending_emails,
    )


# ============================================================
# User Management
# ============================================================
@bp.route("/users")
@login_required
@require_permission("admin:users:manage")
def users():
    """List all users with pagination and filters."""
    page = request.args.get("page", 1, type=int)
    search = request.args.get("search", "").strip()
    role_filter = request.args.get("role", "").strip()
    team_filter = request.args.get("team", "").strip()
    status_filter = request.args.get("status", "").strip()

    query = db.session.query(User)

    if search:
        query = query.filter(
            or_(
                User.email.ilike(f"%{search}%"),
                User.display_name.ilike(f"%{search}%"),
                User.department.ilike(f"%{search}%"),
                User.job_title.ilike(f"%{search}%"),
            )
        )

    if status_filter == "active":
        query = query.filter(User.is_active.is_(True))
    elif status_filter == "inactive":
        query = query.filter(User.is_active.is_(False))

    team_uuid = _parse_uuid(team_filter)
    if team_uuid:
        query = query.join(UserRole, UserRole.user_id == User.id).filter(
            UserRole.scope_id == team_uuid,
            UserRole.is_active.is_(True),
        )
    if role_filter:
        query = query.join(UserRole, UserRole.user_id == User.id).join(Role, Role.id == UserRole.role_id).filter(
            Role.name == role_filter,
            UserRole.is_active.is_(True),
        )

    users_pagination = query.distinct().order_by(User.display_name).paginate(
        page=page, per_page=25, error_out=False
    )

    teams = db.session.query(Team).order_by(Team.name).all()
    roles = db.session.query(Role).order_by(Role.name).all()

    return render_template(
        "admin/users.html",
        users=users_pagination,
        teams=teams,
        roles=roles,
        search=search,
        role_filter=role_filter,
        team_filter=team_filter,
        status_filter=status_filter,
    )


@bp.route("/users/create", methods=["GET", "POST"])
@login_required
@require_permission("admin:users:manage")
def create_user():
    """Create a new user."""
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        display_name = request.form.get("display_name", "").strip()
        job_title = request.form.get("job_title", "").strip()
        department = request.form.get("department", "").strip()
        sg_office = request.form.get("sg_office", "").strip()
        team_uuid = _parse_uuid(request.form.get("team_id"))
        is_active = bool(request.form.get("is_active"))
        password = request.form.get("password", "")
        password_confirm = request.form.get("password_confirm", "")

        if not email or not display_name:
            flash("Email and display name are required.", "error")
            return redirect(url_for("admin.create_user"))

        if password and password != password_confirm:
            flash("Passwords do not match.", "error")
            return redirect(url_for("admin.create_user"))

        if db.session.query(User).filter_by(email=email).first():
            flash("A user with this email already exists.", "error")
            return redirect(url_for("admin.create_user"))

        user = User(
            email=email,
            display_name=display_name,
            job_title=job_title or None,
            department=department or None,
            sg_office=sg_office or None,
            is_active=is_active,
        )
        if password:
            user.set_password(password)
        db.session.add(user)
        db.session.flush()

        if current_user.has_permission("admin:roles:assign"):
            for raw_role_id in request.form.getlist("role_ids"):
                rid = _parse_uuid(raw_role_id)
                if rid and db.session.get(Role, rid):
                    db.session.add(UserRole(
                        user_id=user.id,
                        role_id=rid,
                        scope_id=team_uuid,
                        granted_by_id=current_user.id,
                    ))

        log_audit("create_user", "user", user.id, new_value=email)
        db.session.commit()
        flash("User created successfully.", "success")
        return redirect(url_for("admin.user_detail", user_id=user.id))

    teams = db.session.query(Team).order_by(Team.name).all()
    roles = db.session.query(Role).order_by(Role.name).all()
    return render_template("admin/user_form.html", teams=teams, roles=roles, user=None, user_role_ids=[], user_team_id=None)


@bp.route("/users/<uuid:user_id>")
@login_required
@require_permission("admin:users:view")
def user_detail(user_id: uuid.UUID):
    """View user detail with roles and request history."""
    user = db.session.get(User, user_id)
    if not user:
        abort(404)

    user_roles = (
        db.session.query(UserRole, Role, Team)
        .join(Role, Role.id == UserRole.role_id)
        .outerjoin(Team, Team.id == UserRole.scope_id)
        .filter(UserRole.user_id == user.id)
        .all()
    )

    requests_list = (
        db.session.query(Request)
        .filter_by(requester_id=user.id)
        .order_by(desc(Request.created_at))
        .limit(20)
        .all()
    )

    return render_template(
        "admin/user_detail.html",
        user=user,
        user_roles=user_roles,
        requests=requests_list,
    )


@bp.route("/users/<uuid:user_id>/edit", methods=["GET", "POST"])
@login_required
@require_permission("admin:users:manage")
def edit_user(user_id: uuid.UUID):
    """Edit an existing user."""
    user = db.session.get(User, user_id)
    if not user:
        abort(404)

    if request.method == "POST":
        display_name = request.form.get("display_name", "").strip()
        job_title = request.form.get("job_title", "").strip()
        department = request.form.get("department", "").strip()
        sg_office = request.form.get("sg_office", "").strip()
        team_uuid = _parse_uuid(request.form.get("team_id"))
        is_active = bool(request.form.get("is_active"))
        password = request.form.get("password", "")
        password_confirm = request.form.get("password_confirm", "")

        if not display_name:
            flash("Display name is required.", "error")
            return redirect(url_for("admin.edit_user", user_id=user.id))

        if password and password != password_confirm:
            flash("Passwords do not match.", "error")
            return redirect(url_for("admin.edit_user", user_id=user.id))

        user.display_name = display_name
        user.job_title = job_title or None
        user.department = department or None
        user.sg_office = sg_office or None
        user.is_active = is_active
        if password:
            user.set_password(password)

        if current_user.has_permission("admin:roles:assign"):
            db.session.query(UserRole).filter_by(user_id=user.id).delete()
            for raw_role_id in request.form.getlist("role_ids"):
                rid = _parse_uuid(raw_role_id)
                if rid and db.session.get(Role, rid):
                    db.session.add(UserRole(
                        user_id=user.id,
                        role_id=rid,
                        scope_id=team_uuid,
                        granted_by_id=current_user.id,
                    ))

        log_audit("update_user", "user", user.id, new_value=user.email)
        db.session.commit()
        flash("User updated successfully.", "success")
        return redirect(url_for("admin.user_detail", user_id=user.id))

    teams = db.session.query(Team).order_by(Team.name).all()
    roles = db.session.query(Role).order_by(Role.name).all()
    user_role_ids = [ur.role_id for ur in user.user_roles if ur.is_active]
    user_team_id = next((ur.scope_id for ur in user.user_roles if ur.is_active and ur.scope_id), None)
    return render_template(
        "admin/user_form.html",
        user=user,
        teams=teams,
        roles=roles,
        user_role_ids=user_role_ids,
        user_team_id=user_team_id,
    )


@bp.route("/users/<uuid:user_id>/toggle", methods=["POST"])
@login_required
@require_permission("admin:users:manage")
def toggle_user(user_id: uuid.UUID):
    """Toggle user active status."""
    user = db.session.get(User, user_id)
    if not user:
        abort(404)

    if user.id == current_user.id:
        flash("You cannot deactivate yourself.", "error")
        return redirect(url_for("admin.user_detail", user_id=user.id))

    user.is_active = not user.is_active
    log_audit("toggle_user", "user", user.id, new_value="active" if user.is_active else "inactive")
    db.session.commit()

    status = "activated" if user.is_active else "deactivated"
    flash(f"User {status} successfully.", "success")
    return redirect(url_for("admin.user_detail", user_id=user.id))


# ============================================================
# Role Management
# ============================================================
@bp.route("/roles")
@login_required
@require_permission("admin:roles:manage")
def roles():
    """List all roles."""
    roles_list = db.session.query(Role).order_by(Role.name).all()
    return render_template("admin/roles.html", roles=roles_list)


@bp.route("/roles/create", methods=["GET", "POST"])
@login_required
@require_permission("admin:roles:manage")
def create_role():
    """Create a new role."""
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        description = request.form.get("description", "").strip()
        permission_ids = request.form.getlist("permission_ids")

        if not name:
            flash("Role name is required.", "error")
            return redirect(url_for("admin.create_role"))

        if db.session.query(Role).filter_by(name=name).first():
            flash("A role with this name already exists.", "error")
            return redirect(url_for("admin.create_role"))

        role = Role(name=name, description=description or None)
        db.session.add(role)
        db.session.flush()

        for raw_pid in permission_ids:
            pid = _parse_uuid(raw_pid)
            perm = db.session.get(Permission, pid) if pid else None
            if perm:
                role.permissions.append(perm)

        log_audit("create_role", "role", role.id, new_value=name)
        db.session.commit()
        flash("Role created successfully.", "success")
        return redirect(url_for("admin.roles"))

    permissions = db.session.query(Permission).order_by(Permission.category, Permission.name).all()
    return render_template("admin/role_form.html", role=None, permissions=permissions, role_permission_ids=[])


@bp.route("/roles/<uuid:role_id>/edit", methods=["GET", "POST"])
@login_required
@require_permission("admin:roles:manage")
def edit_role(role_id: uuid.UUID):
    """Edit an existing role."""
    role = db.session.get(Role, role_id)
    if not role:
        abort(404)

    if request.method == "POST":
        description = request.form.get("description", "").strip()
        permission_ids = request.form.getlist("permission_ids")

        role.description = description or None
        role.permissions = []
        for raw_pid in permission_ids:
            pid = _parse_uuid(raw_pid)
            perm = db.session.get(Permission, pid) if pid else None
            if perm:
                role.permissions.append(perm)

        log_audit("update_role", "role", role.id, new_value=role.name)
        db.session.commit()
        flash("Role updated successfully.", "success")
        return redirect(url_for("admin.roles"))

    permissions = db.session.query(Permission).order_by(Permission.category, Permission.name).all()
    role_permission_ids = [p.id for p in role.permissions]
    return render_template(
        "admin/role_form.html",
        role=role,
        permissions=permissions,
        role_permission_ids=role_permission_ids,
    )


@bp.route("/roles/<uuid:role_id>/delete", methods=["POST"])
@login_required
@require_permission("admin:roles:manage")
def delete_role(role_id: uuid.UUID):
    """Delete a role."""
    role = db.session.get(Role, role_id)
    if not role:
        abort(404)

    if role.is_system:
        flash("System roles cannot be deleted.", "error")
        return redirect(url_for("admin.roles"))

    if role.user_roles:
        flash("Cannot delete a role that is assigned to users.", "error")
        return redirect(url_for("admin.roles"))

    db.session.delete(role)
    log_audit("delete_role", "role", role.id, old_value=role.name)
    db.session.commit()
    flash("Role deleted successfully.", "success")
    return redirect(url_for("admin.roles"))


# ============================================================
# Team Management
# ============================================================
@bp.route("/teams")
@login_required
@require_permission("admin:teams:manage")
def teams():
    """List all teams."""
    teams_list = db.session.query(Team).order_by(Team.name).all()
    return render_template("admin/teams.html", teams=teams_list)


@bp.route("/teams/create", methods=["GET", "POST"])
@login_required
@require_permission("admin:teams:manage")
def create_team():
    """Create a new team."""
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        description = request.form.get("description", "").strip()
        sg_office = request.form.get("sg_office", "").strip()
        manager_id = _parse_uuid(request.form.get("manager_id"))

        if not name:
            flash("Team name is required.", "error")
            return redirect(url_for("admin.create_team"))

        if db.session.query(Team).filter_by(name=name).first():
            flash("A team with this name already exists.", "error")
            return redirect(url_for("admin.create_team"))

        team = Team(
            name=name,
            description=description or None,
            sg_office=sg_office or None,
            manager_id=manager_id,
        )
        db.session.add(team)
        db.session.flush()
        log_audit("create_team", "team", team.id, new_value=name)
        db.session.commit()
        flash("Team created successfully.", "success")
        return redirect(url_for("admin.teams"))

    managers = db.session.query(User).filter_by(is_active=True).order_by(User.display_name).all()
    return render_template("admin/team_form.html", team=None, managers=managers, all_users=managers, member_ids=set())


@bp.route("/teams/<uuid:team_id>/edit", methods=["GET", "POST"])
@login_required
@require_permission("admin:teams:manage")
def edit_team(team_id: uuid.UUID):
    """Edit an existing team and its members."""
    team = db.session.get(Team, team_id)
    if not team:
        abort(404)

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        description = request.form.get("description", "").strip()
        sg_office = request.form.get("sg_office", "").strip()
        manager_id = _parse_uuid(request.form.get("manager_id"))

        if not name:
            flash("Team name is required.", "error")
            return redirect(url_for("admin.edit_team", team_id=team.id))

        existing = db.session.query(Team).filter(Team.name == name, Team.id != team.id).first()
        if existing:
            flash("A team with this name already exists.", "error")
            return redirect(url_for("admin.edit_team", team_id=team.id))

        team.name = name
        team.description = description or None
        team.sg_office = sg_office or None
        team.manager_id = manager_id

        # Update team members via UserRole.scope_id
        if "member_ids_present" in request.form:
            selected_ids = {
                uid for raw in request.form.getlist("member_ids")
                if (uid := _parse_uuid(raw)) is not None
            }
            # Remove deselected members from this team
            current_scoped = db.session.query(UserRole).filter(
                UserRole.scope_id == team.id,
                UserRole.is_active.is_(True),
            ).all()
            for ur in current_scoped:
                if ur.user_id not in selected_ids:
                    ur.scope_id = None

            # Add newly selected members to this team
            for uid in selected_ids:
                user_roles = db.session.query(UserRole).filter(
                    UserRole.user_id == uid,
                    UserRole.is_active.is_(True),
                ).all()
                if any(ur.scope_id == team.id for ur in user_roles):
                    continue
                if user_roles:
                    # Scope the user's primary active role to this team
                    user_roles[0].scope_id = team.id
                else:
                    emp_role = db.session.query(Role).filter_by(name="employee").first()
                    if emp_role:
                        db.session.add(UserRole(
                            user_id=uid,
                            role_id=emp_role.id,
                            scope_id=team.id,
                            granted_by_id=current_user.id,
                        ))

        log_audit("update_team", "team", team.id, new_value=name)
        db.session.commit()
        flash("Team updated successfully.", "success")
        return redirect(url_for("admin.teams"))

    managers = db.session.query(User).filter_by(is_active=True).order_by(User.display_name).all()
    member_ids = {
        r[0] for r in db.session.query(UserRole.user_id).filter(
            UserRole.scope_id == team.id,
            UserRole.is_active.is_(True),
        ).distinct().all()
    }
    return render_template("admin/team_form.html", team=team, managers=managers, all_users=managers, member_ids=member_ids)


@bp.route("/teams/<uuid:team_id>/delete", methods=["POST"])
@login_required
@require_permission("admin:teams:manage")
def delete_team(team_id: uuid.UUID):
    """Delete a team."""
    team = db.session.get(Team, team_id)
    if not team:
        abort(404)

    if team.members:
        flash("Cannot delete a team that has members.", "error")
        return redirect(url_for("admin.teams"))

    db.session.delete(team)
    log_audit("delete_team", "team", team.id, old_value=team.name)
    db.session.commit()
    flash("Team deleted successfully.", "success")
    return redirect(url_for("admin.teams"))


# ============================================================
# Audit Logs
# ============================================================
@bp.route("/audit")
@login_required
@require_permission("admin:audit:view")
def audit_logs():
    """View audit logs with filters."""
    page = request.args.get("page", 1, type=int)
    action = request.args.get("action", "").strip()
    resource_type = request.args.get("resource_type", "").strip()
    user_id = request.args.get("user_id", "").strip()
    start_date = request.args.get("start_date", "").strip()
    end_date = request.args.get("end_date", "").strip()

    query = db.session.query(AuditLog)

    if action:
        query = query.filter(AuditLog.action == action)
    if resource_type:
        query = query.filter(AuditLog.resource_type == resource_type)
    actor_uuid = _parse_uuid(user_id)
    if actor_uuid:
        query = query.filter(AuditLog.actor_id == actor_uuid)
    if start_date:
        try:
            query = query.filter(AuditLog.created_at >= datetime.strptime(start_date, "%Y-%m-%d").replace(tzinfo=timezone.utc))
        except ValueError:
            pass
    if end_date:
        try:
            query = query.filter(AuditLog.created_at <= datetime.strptime(end_date, "%Y-%m-%d").replace(hour=23, minute=59, second=59, tzinfo=timezone.utc))
        except ValueError:
            pass

    audits = query.order_by(desc(AuditLog.created_at)).paginate(
        page=page, per_page=50, error_out=False
    )

    actions = [a[0] for a in db.session.query(AuditLog.action).distinct().order_by(AuditLog.action).all()]
    resource_types = [e[0] for e in db.session.query(AuditLog.resource_type).distinct().order_by(AuditLog.resource_type).all()]
    users_list = db.session.query(User).order_by(User.display_name).all()

    return render_template(
        "admin/audit.html",
        audits=audits,
        actions=actions,
        resource_types=resource_types,
        users=users_list,
        filters={
            "action": action,
            "resource_type": resource_type,
            "user_id": user_id,
            "start_date": start_date,
            "end_date": end_date,
        },
    )


# ============================================================
# Email Outbox
# ============================================================
@bp.route("/email-outbox")
@login_required
@require_permission("admin:email:view")
def email_outbox():
    """View email outbox with filters."""
    page = request.args.get("page", 1, type=int)
    status = request.args.get("status", "").strip()
    recipient = request.args.get("recipient", "").strip()

    query = db.session.query(EmailOutbox)

    if status:
        try:
            query = query.filter(EmailOutbox.status == EmailStatus(status.lower()))
        except ValueError:
            pass
    if recipient:
        query = query.filter(
            or_(
                EmailOutbox.to_addresses.ilike(f"%{recipient}%"),
                EmailOutbox.cc_addresses.ilike(f"%{recipient}%"),
                EmailOutbox.subject.ilike(f"%{recipient}%"),
            )
        )

    emails = query.order_by(desc(EmailOutbox.created_at)).paginate(
        page=page, per_page=50, error_out=False
    )

    return render_template(
        "admin/email_outbox.html",
        emails=emails,
        status_filter=status,
        recipient_filter=recipient,
    )


@bp.route("/email-outbox/<uuid:email_id>/retry", methods=["POST"])
@login_required
@require_permission("admin:email:manage")
def retry_email(email_id: uuid.UUID):
    """Retry sending a failed email."""
    from app.services.email_service import send_outbox_email

    email = db.session.get(EmailOutbox, email_id)
    if not email:
        abort(404)
    ok = send_outbox_email(email)
    log_audit("retry_email", "email_outbox", email.id, new_value=email.status.value)
    db.session.commit()
    if ok:
        flash("Email resent successfully.", "success")
    else:
        flash(f"Email retry failed: {email.smtp_response}", "error")
    return redirect(url_for("admin.email_outbox"))


# ============================================================
# Buddy Assignments
# ============================================================
@bp.route("/buddies")
@login_required
@require_permission("admin:teams:manage")
def buddies():
    """List all buddies and manage their assigned employees."""
    from app.models.role_permission import BuddyAssignment

    buddy_users = (
        db.session.query(User)
        .join(UserRole, UserRole.user_id == User.id)
        .join(Role, Role.id == UserRole.role_id)
        .filter(
            Role.name == "buddy",
            UserRole.is_active.is_(True),
            User.is_active.is_(True),
        )
        .order_by(User.display_name)
        .all()
    )
    all_users = db.session.query(User).filter_by(is_active=True).order_by(User.display_name).all()
    assignments = (
        db.session.query(BuddyAssignment)
        .join(User, User.id == BuddyAssignment.employee_id)
        .order_by(User.display_name)
        .all()
    )
    by_buddy: dict[uuid.UUID, list[BuddyAssignment]] = {}
    for a in assignments:
        by_buddy.setdefault(a.buddy_id, []).append(a)

    return render_template(
        "admin/buddies.html",
        buddies=buddy_users,
        all_users=all_users,
        assignments_by_buddy=by_buddy,
    )


@bp.route("/buddies/<uuid:buddy_id>/assign", methods=["POST"])
@login_required
@require_permission("admin:teams:manage")
def assign_buddy_employee(buddy_id: uuid.UUID):
    """Assign an employee to a buddy."""
    from app.models.role_permission import BuddyAssignment

    buddy = db.session.get(User, buddy_id)
    if not buddy or not buddy.has_role("buddy"):
        abort(404)

    employee_id = _parse_uuid(request.form.get("employee_id"))
    if not employee_id:
        flash("Please select an employee to assign.", "error")
        return redirect(url_for("admin.buddies"))

    if employee_id == buddy_id:
        flash("A buddy cannot be assigned to themselves.", "error")
        return redirect(url_for("admin.buddies"))

    employee = db.session.get(User, employee_id)
    if not employee:
        flash("Selected employee not found.", "error")
        return redirect(url_for("admin.buddies"))

    existing = db.session.query(BuddyAssignment).filter_by(
        buddy_id=buddy_id, employee_id=employee_id
    ).first()
    if existing:
        flash(f"{employee.display_name} is already assigned to {buddy.display_name}.", "info")
        return redirect(url_for("admin.buddies"))

    assignment = BuddyAssignment(
        buddy_id=buddy_id,
        employee_id=employee_id,
        assigned_by_id=current_user.id,
    )
    db.session.add(assignment)
    log_audit("assign_buddy", "buddy_assignment", buddy_id, new_value=f"{buddy.email} -> {employee.email}")
    db.session.commit()
    flash(f"Assigned {employee.display_name} to {buddy.display_name}.", "success")
    return redirect(url_for("admin.buddies"))


@bp.route("/buddies/<uuid:buddy_id>/remove/<uuid:employee_id>", methods=["POST"])
@login_required
@require_permission("admin:teams:manage")
def remove_buddy_employee(buddy_id: uuid.UUID, employee_id: uuid.UUID):
    """Remove an employee assignment from a buddy."""
    from app.models.role_permission import BuddyAssignment

    assignment = db.session.query(BuddyAssignment).filter_by(
        buddy_id=buddy_id, employee_id=employee_id
    ).first()
    if not assignment:
        abort(404)

    emp_name = assignment.employee.display_name if assignment.employee else str(employee_id)
    buddy_name = assignment.buddy.display_name if assignment.buddy else str(buddy_id)
    db.session.delete(assignment)
    log_audit("remove_buddy", "buddy_assignment", buddy_id, old_value=f"{buddy_name} -> {emp_name}")
    db.session.commit()
    flash(f"Removed {emp_name} from {buddy_name}.", "success")
    return redirect(url_for("admin.buddies"))


# ============================================================
# Fire Alarm
# ============================================================
@bp.route("/fire-alarm")
@login_required
@require_permission("admin:view")
def fire_alarm():
    """Fire Alarm placeholder page for admins."""
    return render_template("admin/fire_alarm.html")
