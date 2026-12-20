"""Authentication routes: login, logout."""
from __future__ import annotations

from urllib.parse import urljoin, urlparse

from flask import (
    Blueprint,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_required, login_user, logout_user

from app.auth import bp
from app.extensions import db
from app.models.user import User


def _is_safe_redirect_url(target: str | None) -> bool:
    """Only allow relative or same-origin redirects."""
    if not target:
        return False
    ref_url = urlparse(request.host_url)
    test_url = urlparse(urljoin(request.host_url, target))
    return test_url.scheme in ("http", "https") and ref_url.netloc == test_url.netloc


def _get_default_landing_url(user: User) -> str:
    """Return the primary workspace URL tailored to the user's role/permissions."""
    if user.has_permission("admin:view"):
        return url_for("admin.index")
    if user.has_permission("manager:view_team"):
        return url_for("manager.index")
    if user.has_permission("interpreter:coordinate") and user.has_permission("accommodation:coordinate"):
        return url_for("operations.index")
    if user.has_permission("interpreter:coordinate"):
        return url_for("operations.interpreter_queue")
    if user.has_permission("accommodation:coordinate"):
        return url_for("operations.accommodation_queue")
    if user.has_permission("issue:coordinate"):
        return url_for("operations.issue_queue")
    if user.has_permission("media:upload"):
        return url_for("media.library")
    if user.has_permission("content:manage"):
        return url_for("community.manage")
    if user.has_permission("analytics:view"):
        return url_for("analytics.index")
    return url_for("employee.home")


@bp.route("/login", methods=["GET", "POST"])
def login():
    """Login page."""
    if current_user.is_authenticated:
        return redirect(_get_default_landing_url(current_user))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        remember = bool(request.form.get("remember"))

        user = db.session.query(User).filter(User.email == email).first()
        if user and user.check_password(password) and user.is_active:
            login_user(user, remember=remember)
            user.last_login_at = db.func.now()
            db.session.commit()
            flash("Welcome to the Accessibility Hub!", "success")
            next_page = request.args.get("next")
            if not _is_safe_redirect_url(next_page):
                next_page = _get_default_landing_url(user)
            return redirect(next_page)
        else:
            flash("Invalid email or password.", "error")

    return render_template("auth/login.html")


@bp.route("/logout", methods=["GET", "POST"])
@login_required
def logout():
    """Log out the current user."""
    logout_user()
    flash("You have been signed out.", "info")
    return redirect(url_for("auth.login"))
