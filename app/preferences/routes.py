"""Preferences blueprint routes."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone, date, timedelta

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
from app.models.preference import Preference, PreferenceShare, PreferenceCategory, PreferenceVisibility
from app.models.user import User
from app.models.role_permission import Team
from app.security import (
    require_permission,
    require_any_permission,
    log_audit,
)
from app.preferences.forms import (
    PreferenceForm,
    PreferenceShareForm,
    BulkPreferenceForm,
)

bp = Blueprint("preferences", __name__, url_prefix="/preferences")


@bp.route("/")
@login_required
def index():
    """List user's preferences grouped by category."""
    # Get user's own preferences
    own_prefs = db.session.query(Preference).filter_by(
        user_id=current_user.id
    ).order_by(Preference.category, Preference.option_key).all()

    # Group by category
    prefs_by_category = {}
    for pref in own_prefs:
        cat = pref.category.value
        if cat not in prefs_by_category:
            prefs_by_category[cat] = []
        prefs_by_category[cat].append(pref)

    # Get shared preferences (shared with current user)
    shared_prefs = db.session.query(PreferenceShare).filter_by(
        grantee_id=current_user.id
    ).all()

    # Get preferences shared by current user
    my_shares = db.session.query(PreferenceShare).filter_by(
        grantor_id=current_user.id
    ).all()

    return render_template(
        "preferences/index.html",
        prefs_by_category=prefs_by_category,
        shared_prefs=shared_prefs,
        my_shares=my_shares,
    )


@bp.route("/create", methods=["GET", "POST"])
@login_required
@require_permission("preference:manage_own")
def create():
    """Create a new preference."""
    form = PreferenceForm()

    if form.validate_on_submit():
        pref = Preference(
            user_id=current_user.id,
            category=PreferenceCategory(form.category.data),
            option_key=form.option_key.data,
            free_text=form.free_text.data,
            visibility=PreferenceVisibility(form.visibility.data),
        )
        db.session.add(pref)
        db.session.commit()

        log_audit("create", "preference", pref.id, new_value=f"{pref.category.value}.{pref.option_key}")

        flash("Preference created.", "success")
        return redirect(url_for("preferences.index"))

    return render_template("preferences/create.html", form=form)


@bp.route("/<uuid:preference_id>/edit", methods=["GET", "POST"])
@login_required
@require_permission("preference:manage_own")
def edit(preference_id):
    """Edit a preference."""
    pref = db.session.get(Preference, preference_id)
    if not pref:
        from flask import abort
        abort(404)

    if pref.user_id != current_user.id and not current_user.has_role("admin"):
        from flask import abort
        abort(403)

    form = PreferenceForm(obj=pref)

    if form.validate_on_submit():
        old_category = pref.category.value
        old_key = pref.option_key

        pref.category = PreferenceCategory(form.category.data)
        pref.option_key = form.option_key.data
        pref.free_text = form.free_text.data
        pref.visibility = PreferenceVisibility(form.visibility.data)
        pref.updated_at = datetime.now(timezone.utc)

        db.session.commit()

        log_audit("update", "preference", pref.id, old_value=f"{old_category}.{old_key}", new_value=f"{pref.category.value}.{pref.option_key}")

        flash("Preference updated.", "success")
        return redirect(url_for("preferences.index"))

    return render_template("preferences/edit.html", form=form, pref=pref)


@bp.route("/<uuid:preference_id>/delete", methods=["POST"])
@login_required
@require_permission("preference:manage_own")
def delete(preference_id):
    """Delete a preference."""
    pref = db.session.get(Preference, preference_id)
    if not pref:
        from flask import abort
        abort(404)

    if pref.user_id != current_user.id and not current_user.has_role("admin"):
        from flask import abort
        abort(403)

    db.session.delete(pref)
    db.session.commit()

    log_audit("delete", "preference", preference_id)

    flash("Preference deleted.", "success")
    return redirect(url_for("preferences.index"))


@bp.route("/<uuid:preference_id>/share", methods=["GET", "POST"])
@login_required
@require_any_permission("preference:share", "preference:manage_own")
def share(preference_id):
    """Share a preference with another user."""
    pref = db.session.get(Preference, preference_id)
    if not pref:
        from flask import abort
        abort(404)

    if pref.user_id != current_user.id and not current_user.has_role("admin"):
        from flask import abort
        abort(403)

    form = PreferenceShareForm()

    # Populate grantee choices - users in same team or managers
    team_ids = current_user.get_managed_team_ids()
    if team_ids:
        team_members = db.session.query(User).filter(
            User.id.in_(
                db.session.query(User.id).join(Team, Team.id == User.id).filter(Team.id.in_(team_ids))
            )
        ).all()
    else:
        team_members = []

    # Also include users who have shared with current user
    shared_with_me = db.session.query(PreferenceShare).filter_by(grantee_id=current_user.id).all()
    shared_users = [s.grantor for s in shared_with_me]

    all_users = list({u.id: u for u in team_members + shared_users}.values())
    form.grantee_id.choices = [(str(u.id), u.display_name) for u in all_users]

    if form.validate_on_submit():
        # Check if already shared
        existing = db.session.query(PreferenceShare).filter_by(
            preference_id=pref.id,
            grantee_id=uuid.UUID(form.grantee_id.data)
        ).first()

        if existing:
            flash("Already shared with this user.", "error")
            return redirect(url_for("preferences.index"))

        share = PreferenceShare(
            preference_id=pref.id,
            grantor_id=current_user.id,
            grantee_id=uuid.UUID(form.grantee_id.data),
            expires_at=datetime.combine(form.expires_at.data, datetime.min.time(), tzinfo=timezone.utc) if form.expires_at.data else None,
            permissions=form.permissions.data,
        )
        db.session.add(share)
        db.session.commit()

        log_audit("share", "preference", pref.id, new_value=f"shared with {form.grantee_id.data}")

        flash("Preference shared.", "success")
        return redirect(url_for("preferences.index"))

    return render_template("preferences/share.html", form=form, pref=pref)


@bp.route("/share/<uuid:share_id>/revoke", methods=["POST"])
@login_required
@require_permission("preference:share")
def revoke_share(share_id):
    """Revoke a preference share."""
    share = db.session.get(PreferenceShare, share_id)
    if not share:
        from flask import abort
        abort(404)

    if share.grantor_id != current_user.id and not current_user.has_role("admin"):
        from flask import abort
        abort(403)

    db.session.delete(share)
    db.session.commit()

    log_audit("revoke_share", "preference", share.preference_id, old_value=str(share.grantee_id))

    flash("Share revoked.", "success")
    return redirect(url_for("preferences.index"))


@bp.route("/shared")
@login_required
def shared():
    """View preferences shared with current user."""
    shares = db.session.query(PreferenceShare).filter_by(
        grantee_id=current_user.id
    ).all()

    # Filter out expired shares
    active_shares = []
    for share in shares:
        if share.expires_at and share.expires_at < datetime.now(timezone.utc):
            continue
        active_shares.append(share)

    return render_template("preferences/shared.html", shares=active_shares)


@bp.route("/card")
@login_required
def communication_card():
    """Printable and 1-click copy Communication Card summarizing user's Accessibility Passport."""
    own_prefs = db.session.query(Preference).filter_by(
        user_id=current_user.id
    ).order_by(Preference.category, Preference.option_key).all()

    prefs_by_category: dict[str, list[Preference]] = {}
    for pref in own_prefs:
        prefs_by_category.setdefault(pref.category.value, []).append(pref)

    return render_template("preferences/card.html", prefs_by_category=prefs_by_category)