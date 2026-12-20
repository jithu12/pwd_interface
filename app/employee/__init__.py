"""Employee blueprint — employee-facing pages."""
from __future__ import annotations

from flask import Blueprint

bp = Blueprint("employee", __name__)

from app.employee import routes  # noqa: E402,F401