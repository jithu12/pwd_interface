"""Media blueprint and routes."""
from __future__ import annotations

from flask import Blueprint

bp = Blueprint("media", __name__, url_prefix="/media")

from app.media import routes  # noqa: E402,F401