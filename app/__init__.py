"""Accessibility Hub — Flask application factory.

Author: Jithu Paul
"""
from __future__ import annotations

import os
import uuid
from markupsafe import Markup, escape
from flask import Flask, jsonify, render_template, request
from flask_wtf.csrf import CSRFError
from werkzeug.exceptions import HTTPException

from app.config import load_config
from app.extensions import init_extensions


ERROR_CATALOG: dict[int, dict[str, object]] = {
    400: {
        "title": "Bad Request",
        "message": "We could not process your request because some information was missing or invalid.",
        "icon": "exclamation-octagon",
        "tone": "warning",
        "show_login": False,
        "show_retry": False,
    },
    401: {
        "title": "Sign In Required",
        "message": "Please sign in with your account to access this page.",
        "icon": "shield-lock",
        "tone": "warning",
        "show_login": True,
        "show_retry": False,
    },
    403: {
        "title": "Access Denied",
        "message": "You do not have permission to view this page or perform this action.",
        "icon": "shield",
        "tone": "warning",
        "show_login": False,
        "show_retry": False,
    },
    404: {
        "title": "Page Not Found",
        "message": "The page you are looking for does not exist, may have been moved, or the link is outdated.",
        "icon": "search",
        "tone": "info",
        "show_login": False,
        "show_retry": False,
    },
    405: {
        "title": "Method Not Allowed",
        "message": "That action is not supported for this page. Please use the navigation or form buttons provided.",
        "icon": "slash-circle",
        "tone": "warning",
        "show_login": False,
        "show_retry": False,
    },
    408: {
        "title": "Request Timed Out",
        "message": "The server took too long to respond. Please check your connection and try again.",
        "icon": "clock",
        "tone": "warning",
        "show_login": False,
        "show_retry": True,
    },
    410: {
        "title": "Page No Longer Available",
        "message": "This resource has been permanently removed and is no longer available.",
        "icon": "slash-circle",
        "tone": "info",
        "show_login": False,
        "show_retry": False,
    },
    413: {
        "title": "File Too Large",
        "message": "The file you tried to upload exceeds the maximum allowed size (500 MB). Please upload a smaller file.",
        "icon": "upload",
        "tone": "warning",
        "show_login": False,
        "show_retry": False,
    },
    422: {
        "title": "Unable to Process Request",
        "message": "Some submitted data could not be validated. Please review your entries and try again.",
        "icon": "exclamation-triangle",
        "tone": "warning",
        "show_login": False,
        "show_retry": False,
    },
    429: {
        "title": "Too Many Requests",
        "message": "You have sent too many requests in a short time. Please wait a moment and try again.",
        "icon": "hourglass",
        "tone": "warning",
        "show_login": False,
        "show_retry": True,
    },
    500: {
        "title": "Server Error",
        "message": "Something went wrong on our end while processing your request. Please try again in a moment.",
        "icon": "exclamation-triangle",
        "tone": "danger",
        "show_login": False,
        "show_retry": True,
    },
    502: {
        "title": "Bad Gateway",
        "message": "We had trouble communicating with an upstream service. Please try again shortly.",
        "icon": "exclamation-triangle",
        "tone": "danger",
        "show_login": False,
        "show_retry": True,
    },
    503: {
        "title": "Service Temporarily Unavailable",
        "message": "The Accessibility Hub is currently undergoing maintenance or experiencing high load. Please check back shortly.",
        "icon": "clock",
        "tone": "danger",
        "show_login": False,
        "show_retry": True,
    },
    504: {
        "title": "Gateway Timeout",
        "message": "An upstream service did not respond in time. Please try again in a moment.",
        "icon": "clock",
        "tone": "danger",
        "show_login": False,
        "show_retry": True,
    },
}


def _wants_json_response() -> bool:
    """Return True when the client explicitly prefers JSON over HTML."""
    best = request.accept_mimetypes.best_match(["application/json", "text/html"])
    return (
        best == "application/json"
        and request.accept_mimetypes[best] > request.accept_mimetypes["text/html"]
    ) or request.path.startswith("/api/")


def _render_error(code: int, detail: str | None = None, custom_message: str | None = None):
    """Render a consistent error response (HTML or JSON)."""
    meta = ERROR_CATALOG.get(code, ERROR_CATALOG[500])
    title = str(meta["title"])
    message = custom_message or str(meta["message"])
    req_id = uuid.uuid4().hex[:8].upper() if code >= 500 else None

    if _wants_json_response():
        payload = {"error": title, "message": message, "status": code}
        if detail:
            payload["detail"] = detail
        if req_id:
            payload["ref"] = req_id
        return jsonify(payload), code

    template_name = f"errors/{code}.html" if code in ERROR_CATALOG else "errors/error.html"
    return (
        render_template(
            template_name,
            error_code=code,
            error_title=title,
            error_message=message,
            error_icon=str(meta["icon"]),
            error_tone=str(meta["tone"]),
            error_show_login=bool(meta["show_login"]),
            error_show_retry=bool(meta["show_retry"]),
            error_detail=detail,
            request_id=req_id,
        ),
        code,
    )


def create_app(config_object: object | None = None) -> Flask:
    """Create and configure the Flask application."""
    app = Flask(__name__, instance_relative_config=True)

    # Load configuration
    if config_object is None:
        config = load_config()
    else:
        config = config_object

    app.config.update(
        SECRET_KEY=config.secret_key,
        SQLALCHEMY_DATABASE_URI=config.database.url,
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SQLALCHEMY_ENGINE_OPTIONS={
            "pool_pre_ping": True,
            "pool_recycle": 300,
        },
        MAX_CONTENT_LENGTH=500 * 1024 * 1024,  # 500 MB upload limit
        MAIL_SERVER=config.mail.host,
        MAIL_PORT=config.mail.port,
        MAIL_USE_TLS=config.mail.use_tls,
        MAIL_USE_SSL=config.mail.use_ssl,
        MAIL_USERNAME=config.mail.username,
        MAIL_PASSWORD=config.mail.password,
        MAIL_DEFAULT_SENDER=(config.mail.from_name, config.mail.from_address),
        # Custom config for use in services
        APP_CONFIG=config,
    )

    # Ensure instance folder exists
    try:
        os.makedirs(app.instance_path, exist_ok=True)
    except OSError:
        pass

    # Initialize extensions
    init_extensions(app)

    # Safe Markdown Jinja filter for Knowledge Base guides
    @app.template_filter("markdown")
    def markdown_filter(text: str | None) -> Markup:
        if not text:
            return Markup("")
        import markdown as md_lib
        safe_source = str(escape(text))
        html = md_lib.markdown(
            safe_source,
            extensions=["extra", "sane_lists", "nl2br"],
        )
        return Markup(html)

    # Security response headers
    @app.after_request
    def add_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response

    # Register blueprints
    from app.auth import bp as auth_bp
    from app.employee import bp as employee_bp
    from app.interpreter import bp as interpreter_bp
    from app.accommodation import bp as accommodation_bp
    from app.issues import bp as issues_bp
    from app.preferences import bp as preferences_bp
    from app.knowledge import bp as knowledge_bp
    from app.manager import bp as manager_bp
    from app.operations import bp as operations_bp
    from app.analytics import bp as analytics_bp
    from app.admin import bp as admin_bp
    from app.media import bp as media_bp
    from app.community import bp as community_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(employee_bp)
    app.register_blueprint(interpreter_bp)
    app.register_blueprint(accommodation_bp)
    app.register_blueprint(issues_bp)
    app.register_blueprint(preferences_bp)
    app.register_blueprint(knowledge_bp)
    app.register_blueprint(manager_bp)
    app.register_blueprint(operations_bp)
    app.register_blueprint(analytics_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(media_bp)
    app.register_blueprint(community_bp)

    # Error handlers — CSRF, all standard HTTP errors, and catch-all fallbacks
    @app.errorhandler(CSRFError)
    def handle_csrf_error(e: CSRFError):
        return _render_error(
            400,
            custom_message="Your session or form security token expired. Please refresh the page and submit again.",
            detail=e.description,
        )

    @app.errorhandler(HTTPException)
    def handle_http_exception(e: HTTPException):
        code = e.code or 500
        if code >= 500:
            from app.extensions import db
            db.session.rollback()
        detail = None
        if code == 403 and e.description and "Permission required" in e.description:
            detail = e.description
        elif code == 400 and e.description and e.description != HTTPException.description:
            detail = e.description
        return _render_error(code, detail=detail)

    @app.errorhandler(Exception)
    def handle_unexpected_error(e: Exception):
        from app.extensions import db
        db.session.rollback()
        app.logger.exception("Unhandled exception: %s", e)
        return _render_error(500)

    # Health check
    @app.route("/healthz")
    def healthz():
        return {"status": "ok"}

    # Context processors
    @app.context_processor
    def inject_config():
        from flask import current_app
        from datetime import date, timedelta
        from app.models.request import RequestStatus, RequestPriority
        from app.models.issue import IssueImpact
        config = current_app.config.get("APP_CONFIG")

        def status_badge_class(status: RequestStatus) -> str:
            """Return semantic badge class for request status."""
            mapping = {
                RequestStatus.APPLIED: "secondary",
                RequestStatus.SUBMITTED: "info",
                RequestStatus.IN_REVIEW: "warning",
                RequestStatus.NEEDS_INFORMATION: "warning",
                RequestStatus.APPROVED: "success",
                RequestStatus.GATE_PASS_PENDING: "info",
                RequestStatus.ASSIGNED: "primary",
                RequestStatus.CONFIRMED: "primary",
                RequestStatus.IN_PROGRESS: "info",
                RequestStatus.COMPLETED: "success",
                RequestStatus.DECLINED: "danger",
                RequestStatus.CANCELLED: "secondary",
                RequestStatus.ESCALATED: "danger",
                RequestStatus.UNFULFILLED: "warning",
                RequestStatus.REOPENED: "warning",
                RequestStatus.REPORTED: "secondary",
                RequestStatus.TRIAGED: "info",
                RequestStatus.RESOLVED: "success",
                RequestStatus.VERIFIED: "success",
            }
            return mapping.get(status, "secondary")

        def priority_badge_class(priority: RequestPriority) -> str:
            """Return semantic badge class for request priority."""
            mapping = {
                RequestPriority.LOW: "secondary",
                RequestPriority.MEDIUM: "info",
                RequestPriority.HIGH: "warning",
                RequestPriority.URGENT: "danger",
            }
            return mapping.get(priority, "secondary")

        def impact_badge_class(impact: IssueImpact) -> str:
            """Return semantic badge class for issue impact."""
            mapping = {
                IssueImpact.LOW: "success",
                IssueImpact.MEDIUM: "warning",
                IssueImpact.HIGH: "danger",
                IssueImpact.CRITICAL: "dark",
            }
            return mapping.get(impact, "secondary")

        from flask_login import current_user
        unread_notifications = 0
        if current_user.is_authenticated:
            from app.extensions import db
            from app.models.content import Notification
            unread_notifications = (
                db.session.query(Notification)
                .filter(Notification.user_id == current_user.id, Notification.read_at.is_(None))
                .count()
            )

        return {
            "app_timezone": config.timezone if config else "Asia/Kolkata",
            "app_author": "Jithu Paul",
            "color_brand": "#1d4ed8",
            "demo_mode": config.demo_role_switch if config else False,
            "today": date.today(),
            "timedelta": timedelta,
            "status_badge_class": status_badge_class,
            "priority_badge_class": priority_badge_class,
            "impact_badge_class": impact_badge_class,
            "unread_notification_count": unread_notifications,
        }

    return app
