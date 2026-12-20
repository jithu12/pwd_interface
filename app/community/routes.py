"""Routes for Employee Community / Social Blog feed."""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

from flask import (
    abort,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)
from flask_login import current_user, login_required
from sqlalchemy import desc, or_

from app.community import bp
from app.community.forms import BlogPostForm
from app.extensions import db
from app.models.blog import BLOG_CATEGORY_LABELS, BlogCategory, BlogLike, BlogPost
from app.security import log_audit, require_permission

ALLOWED_IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp", "gif"}
ALLOWED_IMAGE_MIMES = {"image/jpeg", "image/png", "image/webp", "image/gif"}
MAX_IMAGE_BYTES = 10 * 1024 * 1024  # 10 MB


def _get_blog_upload_dir() -> Path:
    root = Path(current_app.config.get("MEDIA_ROOT", current_app.instance_path))
    upload_dir = root / "media" / "blog"
    upload_dir.mkdir(parents=True, exist_ok=True)
    return upload_dir


def _slugify(title: str, existing_id: uuid.UUID | None = None) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", (title or "").lower()).strip("-") or "post"
    base = base[:180]
    slug = base
    counter = 2
    while True:
        existing = db.session.query(BlogPost).filter_by(slug=slug).first()
        if not existing or (existing_id and existing.id == existing_id):
            return slug
        slug = f"{base}-{counter}"
        counter += 1


def _validate_and_save_image(file_storage) -> tuple[str, str, str] | tuple[None, None, None]:
    """Validate uploaded image extension, MIME type, magic bytes, and size; save with UUID name."""
    if not file_storage or not file_storage.filename:
        return None, None, None

    original_name = file_storage.filename
    ext = original_name.rsplit(".", 1)[-1].lower() if "." in original_name else ""
    mime = (file_storage.mimetype or "").lower()

    if ext not in ALLOWED_IMAGE_EXTENSIONS or mime not in ALLOWED_IMAGE_MIMES:
        raise ValueError("Invalid image format. Please upload JPG, PNG, WebP, or GIF.")

    header = file_storage.read(16)
    file_storage.seek(0, 2)
    size = file_storage.tell()
    file_storage.seek(0)

    if size == 0:
        raise ValueError("Uploaded image file is empty.")
    if size > MAX_IMAGE_BYTES:
        raise ValueError("Image is too large. Maximum size is 10 MB.")

    valid_magic = (
        header.startswith(b"\xff\xd8\xff")  # JPEG
        or header.startswith(b"\x89PNG\r\n\x1a\n")  # PNG
        or header.startswith(b"GIF87a")
        or header.startswith(b"GIF89a")
        or (header.startswith(b"RIFF") and header[8:12] == b"WEBP")  # WebP
    )
    if not valid_magic:
        raise ValueError("The uploaded file does not appear to be a valid image.")

    stored_name = f"{uuid.uuid4().hex}.{ext}"
    dest = _get_blog_upload_dir() / stored_name
    file_storage.save(str(dest))
    return stored_name, original_name[:255], mime


def _delete_image_file(filename: str | None) -> None:
    if not filename:
        return
    path = _get_blog_upload_dir() / filename
    try:
        if path.exists():
            path.unlink()
    except OSError:
        current_app.logger.warning("Could not delete blog image: %s", path)


@bp.route("/")
@login_required
def index():
    """Employee community blog / social feed."""
    category_filter = request.args.get("category", "").strip().lower()
    search = request.args.get("q", "").strip()
    page = request.args.get("page", 1, type=int)

    can_manage = current_user.has_permission("content:manage")
    query = db.session.query(BlogPost)
    if not can_manage:
        query = query.filter(BlogPost.is_published.is_(True))
    else:
        query = query.filter(BlogPost.is_published.is_(True))

    active_category = None
    if category_filter:
        try:
            active_category = BlogCategory(category_filter)
            query = query.filter(BlogPost.category == active_category)
        except ValueError:
            active_category = None

    if search:
        query = query.filter(
            or_(
                BlogPost.title.ilike(f"%{search}%"),
                BlogPost.summary.ilike(f"%{search}%"),
                BlogPost.content_md.ilike(f"%{search}%"),
            )
        )

    pagination = query.order_by(desc(BlogPost.is_pinned), desc(BlogPost.created_at)).paginate(
        page=page, per_page=9, error_out=False
    )

    featured_post = None
    feed_posts = list(pagination.items)
    if page == 1 and not search and not active_category and feed_posts:
        featured_post = feed_posts[0]
        feed_posts = feed_posts[1:]

    return render_template(
        "community/index.html",
        featured_post=featured_post,
        posts=feed_posts,
        pagination=pagination,
        categories=BLOG_CATEGORY_LABELS,
        active_category=category_filter,
        search=search,
        can_manage=can_manage,
    )


@bp.route("/manage")
@login_required
@require_permission("content:manage")
def manage():
    """Manage all blog posts (published & drafts)."""
    posts = (
        db.session.query(BlogPost)
        .order_by(desc(BlogPost.is_pinned), desc(BlogPost.created_at))
        .all()
    )
    return render_template("community/manage.html", posts=posts)


@bp.route("/create", methods=["GET", "POST"])
@login_required
@require_permission("content:manage")
def create():
    """Create a new community blog post."""
    form = BlogPostForm()
    if form.validate_on_submit():
        try:
            img_name, img_orig, img_mime = _validate_and_save_image(form.cover_image.data)
        except ValueError as err:
            flash(str(err), "error")
            return render_template("community/form.html", form=form, post=None), 400

        post = BlogPost(
            title=form.title.data.strip(),
            slug=_slugify(form.title.data.strip()),
            summary=(form.summary.data or "").strip() or None,
            content_md=form.content_md.data,
            category=BlogCategory(form.category.data),
            image_filename=img_name,
            image_original_name=img_orig,
            image_mime_type=img_mime,
            author_id=current_user.id,
            is_pinned=bool(form.is_pinned.data),
            is_published=bool(form.is_published.data),
        )
        db.session.add(post)
        db.session.flush()
        log_audit("create_blog_post", "blog_post", post.id, new_value=post.title)
        db.session.commit()

        flash("Post published!" if post.is_published else "Draft saved.", "success")
        return redirect(url_for("community.detail", slug=post.slug))

    return render_template("community/form.html", form=form, post=None)


@bp.route("/<uuid:post_id>/edit", methods=["GET", "POST"])
@login_required
@require_permission("content:manage")
def edit(post_id: uuid.UUID):
    """Edit an existing blog post."""
    post = db.session.get(BlogPost, post_id)
    if not post:
        abort(404)

    form = BlogPostForm(obj=post)
    if request.method == "GET":
        form.category.data = post.category.value

    if form.validate_on_submit():
        if form.remove_image.data and post.image_filename:
            _delete_image_file(post.image_filename)
            post.image_filename = None
            post.image_original_name = None
            post.image_mime_type = None

        if form.cover_image.data and form.cover_image.data.filename:
            try:
                img_name, img_orig, img_mime = _validate_and_save_image(form.cover_image.data)
            except ValueError as err:
                flash(str(err), "error")
                return render_template("community/form.html", form=form, post=post), 400
            _delete_image_file(post.image_filename)
            post.image_filename = img_name
            post.image_original_name = img_orig
            post.image_mime_type = img_mime

        post.title = form.title.data.strip()
        post.summary = (form.summary.data or "").strip() or None
        post.content_md = form.content_md.data
        post.category = BlogCategory(form.category.data)
        post.is_pinned = bool(form.is_pinned.data)
        post.is_published = bool(form.is_published.data)
        post.updated_at = datetime.now(timezone.utc)

        log_audit("update_blog_post", "blog_post", post.id, new_value=post.title)
        db.session.commit()
        flash("Post updated successfully.", "success")
        return redirect(url_for("community.detail", slug=post.slug))

    return render_template("community/form.html", form=form, post=post)


@bp.route("/<uuid:post_id>/delete", methods=["POST"])
@login_required
@require_permission("content:manage")
def delete(post_id: uuid.UUID):
    """Delete a blog post and its cover image."""
    post = db.session.get(BlogPost, post_id)
    if not post:
        abort(404)

    _delete_image_file(post.image_filename)
    log_audit("delete_blog_post", "blog_post", post.id, old_value=post.title)
    db.session.delete(post)
    db.session.commit()
    flash("Post deleted.", "success")
    return redirect(url_for("community.manage"))


@bp.route("/<uuid:post_id>/like", methods=["POST"])
@login_required
def toggle_like(post_id: uuid.UUID):
    """Toggle like reaction for the current employee."""
    post = db.session.get(BlogPost, post_id)
    if not post or (not post.is_published and not current_user.has_permission("content:manage")):
        abort(404)

    existing = db.session.query(BlogLike).filter_by(post_id=post.id, user_id=current_user.id).first()
    if existing:
        db.session.delete(existing)
        liked = False
    else:
        db.session.add(BlogLike(post_id=post.id, user_id=current_user.id))
        liked = True

    db.session.commit()
    count = db.session.query(BlogLike).filter_by(post_id=post.id).count()

    if request.headers.get("X-Requested-With") == "fetch" or "application/json" in request.headers.get("Accept", ""):
        return jsonify({"liked": liked, "count": count})

    return redirect(request.referrer or url_for("community.detail", slug=post.slug))


@bp.route("/image/<uuid:post_id>")
@login_required
def serve_image(post_id: uuid.UUID):
    """Serve uploaded blog cover image safely."""
    post = db.session.get(BlogPost, post_id)
    if not post or not post.image_filename:
        abort(404)
    if not post.is_published and not current_user.has_permission("content:manage"):
        abort(403)

    path = _get_blog_upload_dir() / post.image_filename
    if not path.exists():
        abort(404)
    return send_file(str(path), mimetype=post.image_mime_type or "image/jpeg")


@bp.route("/<slug>")
@login_required
def detail(slug: str):
    """View a single blog post."""
    post = db.session.query(BlogPost).filter_by(slug=slug).first()
    if not post:
        abort(404)
    if not post.is_published and not current_user.has_permission("content:manage"):
        abort(403)

    related_posts = (
        db.session.query(BlogPost)
        .filter(
            BlogPost.is_published.is_(True),
            BlogPost.id != post.id,
        )
        .order_by(desc(BlogPost.created_at))
        .limit(3)
        .all()
    )

    return render_template(
        "community/detail.html",
        post=post,
        related_posts=related_posts,
        can_manage=current_user.has_permission("content:manage"),
    )
