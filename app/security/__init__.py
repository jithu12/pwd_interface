"""Security utilities: RBAC decorators, permission checks."""
from __future__ import annotations

from functools import wraps
from typing import Callable, Optional
from uuid import UUID

from flask import abort
from flask_login import current_user

from app.extensions import db
from app.models.role_permission import Permission, Role, UserRole, Team
from app.models.user import User


def get_effective_role(user: User) -> Optional[str]:
    """Get the effective role for the current request."""
    # Return the highest-priority global role
    roles = (
        db.session.query(Role.name)
        .join(UserRole, UserRole.role_id == Role.id)
        .filter(UserRole.user_id == user.id, UserRole.is_active.is_(True), Role.is_active.is_(True))
        .all()
    )
    if not roles:
        return None
    # Priority order
    priority = {
        "admin": 100,
        "coordinator": 90,
        "manager": 60,
        "buddy": 20,
        "employee": 10,
    }
    return max(roles, key=lambda r: priority.get(r.name, 0)).name


def has_permission(perm_name: str, scope_id: Optional[UUID] = None) -> bool:
    """Check if current user has a permission."""
    if not current_user.is_authenticated:
        return False
    return current_user.has_permission(perm_name, scope_id)


def has_role(role_name: str, scope_id: Optional[UUID] = None) -> bool:
    """Check if current user has a role."""
    if not current_user.is_authenticated:
        return False
    return current_user.has_role(role_name, scope_id)


def require_permission(perm_name: str, scope_arg: Optional[str] = None):
    """Decorator: require a permission (optionally scoped to a route argument)."""

    def decorator(f: Callable):
        @wraps(f)
        def wrapped(*args, **kwargs):
            scope_id = None
            if scope_arg and scope_arg in kwargs:
                try:
                    scope_id = UUID(kwargs[scope_arg])
                except ValueError:
                    pass
            if not has_permission(perm_name, scope_id):
                abort(403, description=f"Permission required: {perm_name}")
            return f(*args, **kwargs)

        return wrapped

    return decorator


def require_role(role_name: str, scope_arg: Optional[str] = None):
    """Decorator: require a role (optionally scoped)."""

    def decorator(f: Callable):
        @wraps(f)
        def wrapped(*args, **kwargs):
            scope_id = None
            if scope_arg and scope_arg in kwargs:
                try:
                    scope_id = UUID(kwargs[scope_arg])
                except ValueError:
                    pass
            if not has_role(role_name, scope_id):
                abort(403, description=f"Role required: {role_name}")
            return f(*args, **kwargs)

        return wrapped

    return decorator


def require_any_permission(*perm_names: str, scope_arg: Optional[str] = None):
    """Decorator: require at least one of the given permissions."""

    def decorator(f: Callable):
        @wraps(f)
        def wrapped(*args, **kwargs):
            scope_id = None
            if scope_arg and scope_arg in kwargs:
                try:
                    scope_id = UUID(kwargs[scope_arg])
                except ValueError:
                    pass
            if not any(has_permission(p, scope_id) for p in perm_names):
                abort(403, description=f"One of permissions required: {', '.join(perm_names)}")
            return f(*args, **kwargs)

        return wrapped

    return decorator


def _get_managed_member_ids(manager: User) -> set[UUID]:
    """Return user IDs of members belonging to teams managed by manager."""
    team_ids = manager.get_managed_team_ids()
    if not team_ids:
        return set()
    rows = db.session.query(UserRole.user_id).filter(
        UserRole.scope_id.in_(team_ids),
        UserRole.is_active.is_(True),
    ).all()
    return {r[0] for r in rows}


def get_buddy_employee_ids(buddy: User) -> set[UUID]:
    """Return user IDs of employees assigned to this buddy."""
    from app.models.role_permission import BuddyAssignment

    rows = db.session.query(BuddyAssignment.employee_id).filter(
        BuddyAssignment.buddy_id == buddy.id,
    ).all()
    return {r[0] for r in rows}


def get_on_behalf_users(user: User) -> list[User]:
    """Return active users that `user` is permitted to submit requests on behalf of."""
    if not user or not user.is_authenticated:
        return []
    if user.has_role("admin"):
        return (
            db.session.query(User)
            .filter(User.is_active.is_(True), User.id != user.id)
            .order_by(User.display_name)
            .all()
        )
    allowed_ids: set[UUID] = set()
    if user.has_role("manager"):
        allowed_ids |= _get_managed_member_ids(user)
    if user.has_role("buddy"):
        allowed_ids |= get_buddy_employee_ids(user)
    allowed_ids.discard(user.id)
    if not allowed_ids:
        return []
    return (
        db.session.query(User)
        .filter(User.id.in_(allowed_ids), User.is_active.is_(True))
        .order_by(User.display_name)
        .all()
    )


def can_access_request(request_obj) -> bool:
    """Check if current user can access a request (object-level permission)."""
    if not current_user.is_authenticated:
        return False

    # Admins can access any request
    if has_role("admin"):
        return True

    # Requester, subject, or assignee can always access
    if request_obj.requester_id == current_user.id:
        return True
    if request_obj.subject_id == current_user.id:
        return True
    if request_obj.assignee_id == current_user.id:
        return True

    # Coordinators can access requests in their domain
    if has_permission("interpreter:coordinate") and request_obj.request_type.value == "interpreter":
        return True
    if has_permission("accommodation:coordinate") and request_obj.request_type.value == "accommodation":
        return True
    if has_permission("issue:coordinate") and request_obj.request_type.value == "issue":
        return True

    # Managers can access requests for their team members
    if has_role("manager"):
        team_ids = set(current_user.get_managed_team_ids())
        member_ids = _get_managed_member_ids(current_user)
        if request_obj.subject_id in member_ids or request_obj.owner_team_id in team_ids:
            return True

    return False


def can_access_user_profile(target_user_id: UUID) -> bool:
    """Check if current user can view another user's profile/preferences."""
    if not current_user.is_authenticated:
        return False
    if current_user.id == target_user_id:
        return True
    if has_role("admin"):
        return True
    if has_role("manager"):
        if target_user_id in _get_managed_member_ids(current_user):
            return True
    return False


def log_audit(
    action: str,
    resource_type: str,
    resource_id: UUID | None = None,
    old_value: str | None = None,
    new_value: str | None = None,
):
    """Write an audit log entry."""
    from app.models.audit import AuditLog
    from flask import request

    if not current_user.is_authenticated:
        actor_id = None
    else:
        actor_id = current_user.id

    audit = AuditLog(
        actor_id=actor_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        old_value=old_value,
        new_value=new_value,
        ip_address=request.remote_addr if request else None,
        user_agent=request.headers.get("User-Agent") if request else None,
    )
    db.session.add(audit)
    # Don't commit here — let the calling transaction handle it