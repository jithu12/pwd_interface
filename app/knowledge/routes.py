"""Knowledge blueprint routes."""
from __future__ import annotations

import os
from pathlib import Path
from flask import (
    Blueprint,
    flash,
    redirect,
    render_template,
    request,
    url_for,
    send_file,
)
from flask_login import current_user, login_required
from sqlalchemy import desc

from app.extensions import db
from app.models.content import Guide, PhraseTemplate, Notification
from app.models.media import Media, VideoCategory
from app.security import require_permission
from app.knowledge.forms import GuideForm, PhraseTemplateForm

bp = Blueprint("knowledge", __name__, url_prefix="/knowledge")

# Path to dummy video file - resolve from current working directory
def get_dummy_video_path():
    """Get the path to the dummy video file."""
    # Try to find the media/videos/sample.mp4 from the project root
    cwd = Path.cwd()
    video_path = cwd / "media" / "videos" / "sample.mp4"
    if video_path.exists():
        return video_path

    # Fallback: try relative to this file
    base_dir = Path(__file__).resolve().parent.parent.parent
    video_path = base_dir / "media" / "videos" / "sample.mp4"
    if video_path.exists():
        return video_path

    return None


@bp.route("/video/dummy")
@login_required
def dummy_video():
    """Serve the dummy video file for guide viewing."""
    video_path = get_dummy_video_path()
    if video_path and video_path.exists():
        return send_file(str(video_path), mimetype="video/mp4")
    from flask import abort
    abort(404)


@bp.route("/")
@login_required
def index():
    """Knowledge base index with category tabs."""
    # Get published guides by category
    categories = ["teams", "windows", "m365", "everyday"]
    guides_by_category = {}

    for cat in categories:
        guides = db.session.query(Guide).filter_by(
            category=cat,
            is_published=True
        ).order_by(Guide.title).all()
        guides_by_category[cat] = guides

    # Get published videos by category for toolkit sections
    toolkit_video_categories = {
        "teams": VideoCategory.TOOLKIT_TEAMS,
        "windows": VideoCategory.TOOLKIT_WINDOWS,
        "m365": VideoCategory.TOOLKIT_M365,
        "everyday": VideoCategory.TOOLKIT_EVERYDAY,
    }
    videos_by_category = {}

    for cat, vid_cat in toolkit_video_categories.items():
        videos = db.session.query(Media).filter_by(
            video_category=vid_cat,
            is_published=True
        ).order_by(Media.uploaded_at.desc()).all()
        videos_by_category[cat] = videos

    return render_template(
        "knowledge/index.html",
        guides_by_category=guides_by_category,
        videos_by_category=videos_by_category,
        categories=categories,
    )


BUILT_IN_GUIDES: dict[str, dict[str, str]] = {
    "feedback": {
        "title": "Give Feedback",
        "category": "everyday",
        "icon": "heart",
        "description": "This feedback guide hasn't been published yet. In the meantime, you can share ideas, suggestions, or accessibility feedback directly with our support team by email.",
    },
    "work-with-interpreter": {
        "title": "How to Work with an Interpreter",
        "category": "everyday",
        "icon": "sign-language",
        "description": "Practical guidance on preparing for, running, and wrapping up meetings with an ISL interpreter will appear here once published by our content team.",
    },
    "isl-basics": {
        "title": "ISL Basics Guide",
        "category": "everyday",
        "icon": "sign-language",
        "description": "Our Indian Sign Language basics reference guide hasn't been published yet. Check back soon or explore the ISL Basics Videos section.",
    },
    "accessible-rooms": {
        "title": "Accessible Meeting Rooms",
        "category": "everyday",
        "icon": "building",
        "description": "Information about accessible meeting rooms, equipment, and seating arrangements across offices will appear here once published by our content team.",
    },
}


@bp.route("/guide/<slug>")
@login_required
def guide_detail(slug):
    """View a specific guide (or a friendly placeholder for built-in unpublished guides)."""
    guide = db.session.query(Guide).filter_by(slug=slug).first()
    if not guide:
        meta = BUILT_IN_GUIDES.get(slug)
        if meta:
            return render_template(
                "knowledge/guide_empty.html",
                slug=slug,
                meta=meta,
                can_manage=current_user.has_permission("content:manage"),
            )
        from flask import abort
        abort(404)

    if not guide.is_published and not current_user.has_permission("content:manage"):
        from flask import abort
        abort(404)

    related = (
        db.session.query(Guide)
        .filter(Guide.category == guide.category, Guide.is_published.is_(True))
        .order_by(Guide.title)
        .all()
    )
    return render_template(
        "knowledge/guide.html",
        guide=guide,
        guides_by_category={guide.category: related},
    )


@bp.route("/phrases")
@login_required
def phrases():
    """Communication phrases by category."""
    categories = ["ask_repeat", "ask_text", "meeting_setup", "give_context"]
    phrases_by_category = {}

    for cat in categories:
        phrases = db.session.query(PhraseTemplate).filter_by(
            category=cat,
            is_shared=True
        ).order_by(PhraseTemplate.phrase_text).all()
        phrases_by_category[cat] = phrases

    return render_template(
        "knowledge/phrases.html",
        phrases_by_category=phrases_by_category,
        categories=categories,
    )


@bp.route("/search")
@login_required
def search():
    """Search guides and phrases."""
    query = request.args.get("q", "").strip()

    guides = []
    phrases = []

    if query:
        guides = db.session.query(Guide).filter(
            Guide.is_published == True,
            (Guide.title.ilike(f"%{query}%")) | (Guide.content_md.ilike(f"%{query}%"))
        ).all()

        phrases = db.session.query(PhraseTemplate).filter(
            PhraseTemplate.is_shared == True,
            PhraseTemplate.phrase_text.ilike(f"%{query}%")
        ).all()

    return render_template(
        "knowledge/search.html",
        query=query,
        guides=guides,
        phrases=phrases,
    )


@bp.route("/isl-basics")
@login_required
def isl_basics():
    """ISL Basics videos page."""
    # Get published ISL Basics videos
    videos = db.session.query(Media).filter_by(
        video_category=VideoCategory.ISL_BASICS,
        is_published=True
    ).order_by(Media.uploaded_at.desc()).all()

    return render_template(
        "knowledge/isl_basics.html",
        videos=videos,
    )


@bp.route("/accessibility-checker")
@login_required
def accessibility_checker():
    """Accessibility Checker videos page."""
    # Get published Accessibility Checker videos
    videos = db.session.query(Media).filter_by(
        video_category=VideoCategory.ACCESSIBILITY_CHECKER,
        is_published=True
    ).order_by(Media.uploaded_at.desc()).all()

    return render_template(
        "knowledge/accessibility_checker.html",
        videos=videos,
    )


# Admin routes for content management
@bp.route("/admin/guides")
@login_required
@require_permission("content:manage")
def admin_guides():
    """List all guides for admin."""
    guides = db.session.query(Guide).order_by(desc(Guide.created_at)).all()
    return render_template("knowledge/admin_guides.html", guides=guides)


@bp.route("/admin/guides/create", methods=["GET", "POST"])
@login_required
@require_permission("content:manage")
def admin_create_guide():
    """Create a new guide."""
    form = GuideForm()
    if request.method == "GET":
        if request.args.get("slug"):
            form.slug.data = request.args.get("slug", "")[:100]
        if request.args.get("title"):
            form.title.data = request.args.get("title", "")[:255]
        cat = request.args.get("category", "")
        if cat in ("teams", "windows", "m365", "everyday"):
            form.category.data = cat

    if form.validate_on_submit():
        # Determine video URL
        video_url = None
        if form.use_dummy_video.data:
            video_url = url_for("knowledge.dummy_video", _external=True)
        elif form.video_url.data:
            video_url = form.video_url.data

        guide = Guide(
            slug=form.slug.data,
            title=form.title.data,
            category=form.category.data,
            content_md=form.content_md.data,
            video_url=video_url,
            is_published=form.is_published.data,
            owner_id=current_user.id,
        )
        db.session.add(guide)
        db.session.commit()

        flash("Guide created.", "success")
        return redirect(url_for("knowledge.admin_guides"))

    return render_template("knowledge/admin_guide_form.html", form=form, guide=None)


@bp.route("/admin/guides/<uuid:guide_id>/edit", methods=["GET", "POST"])
@login_required
@require_permission("content:manage")
def admin_edit_guide(guide_id):
    """Edit a guide."""
    guide = db.session.get(Guide, guide_id)
    if not guide:
        from flask import abort
        abort(404)

    form = GuideForm(obj=guide)

    if form.validate_on_submit():
        guide.slug = form.slug.data
        guide.title = form.title.data
        guide.category = form.category.data
        guide.content_md = form.content_md.data

        # Handle video URL
        if form.remove_video.data:
            guide.video_url = None
        elif form.use_dummy_video.data:
            guide.video_url = url_for("knowledge.dummy_video", _external=True)
        elif form.video_url.data:
            guide.video_url = form.video_url.data

        guide.is_published = form.is_published.data

        db.session.commit()

        flash("Guide updated.", "success")
        return redirect(url_for("knowledge.admin_guides"))

    return render_template("knowledge/admin_guide_form.html", form=form, guide=guide)


@bp.route("/admin/guides/<uuid:guide_id>/delete", methods=["POST"])
@login_required
@require_permission("content:manage")
def admin_delete_guide(guide_id):
    """Delete a guide."""
    guide = db.session.get(Guide, guide_id)
    if not guide:
        from flask import abort
        abort(404)

    db.session.delete(guide)
    db.session.commit()

    flash("Guide deleted.", "success")
    return redirect(url_for("knowledge.admin_guides"))


@bp.route("/admin/phrases")
@login_required
@require_permission("content:manage")
def admin_phrases():
    """List all phrases for admin."""
    phrases = db.session.query(PhraseTemplate).order_by(PhraseTemplate.category, PhraseTemplate.phrase_text).all()
    return render_template("knowledge/admin_phrases.html", phrases=phrases)


@bp.route("/admin/phrases/create", methods=["GET", "POST"])
@login_required
@require_permission("content:manage")
def admin_create_phrase():
    """Create a new phrase template."""
    form = PhraseTemplateForm()

    if form.validate_on_submit():
        phrase = PhraseTemplate(
            category=form.category.data,
            phrase_text=form.phrase_text.data,
            is_shared=form.is_shared.data,
            created_by_id=current_user.id,
        )
        db.session.add(phrase)
        db.session.commit()

        flash("Phrase template created.", "success")
        return redirect(url_for("knowledge.admin_phrases"))

    return render_template("knowledge/admin_phrase_form.html", form=form, phrase=None)


@bp.route("/admin/phrases/<uuid:phrase_id>/edit", methods=["GET", "POST"])
@login_required
@require_permission("content:manage")
def admin_edit_phrase(phrase_id):
    """Edit a phrase template."""
    phrase = db.session.get(PhraseTemplate, phrase_id)
    if not phrase:
        from flask import abort
        abort(404)

    form = PhraseTemplateForm(obj=phrase)

    if form.validate_on_submit():
        phrase.category = form.category.data
        phrase.phrase_text = form.phrase_text.data
        phrase.is_shared = form.is_shared.data

        db.session.commit()

        flash("Phrase template updated.", "success")
        return redirect(url_for("knowledge.admin_phrases"))

    return render_template("knowledge/admin_phrase_form.html", form=form, phrase=phrase)


@bp.route("/admin/phrases/<uuid:phrase_id>/delete", methods=["POST"])
@login_required
@require_permission("content:manage")
def admin_delete_phrase(phrase_id):
    """Delete a phrase template."""
    phrase = db.session.get(PhraseTemplate, phrase_id)
    if not phrase:
        from flask import abort
        abort(404)

    db.session.delete(phrase)
    db.session.commit()

    flash("Phrase template deleted.", "success")
    return redirect(url_for("knowledge.admin_phrases"))