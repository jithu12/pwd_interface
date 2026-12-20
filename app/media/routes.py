"""Media blueprint routes: upload, library, playback, management."""
from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

from flask import (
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
from werkzeug.utils import secure_filename

from app.extensions import db
from app.media import bp
from app.models.media import Media
from app.models.role_permission import Team
from app.security import require_permission

# Configuration
ALLOWED_EXTENSIONS = {"mp4", "webm", "ogg"}
ALLOWED_MIME_TYPES = {"video/mp4", "video/webm", "video/ogg"}
MAX_FILE_SIZE = 500 * 1024 * 1024  # 500MB


def get_media_root() -> Path:
    """Get the media storage root directory."""
    root = Path(current_app.config.get("MEDIA_ROOT", current_app.instance_path))
    media_dir = root / "media" / "uploads"
    media_dir.mkdir(parents=True, exist_ok=True)
    return media_dir


def allowed_file(filename: str, mime_type: str) -> bool:
    """Check if file extension and MIME type are allowed."""
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    return ext in ALLOWED_EXTENSIONS and mime_type in ALLOWED_MIME_TYPES


def generate_filename(original_filename: str) -> str:
    """Generate unique filename: YYYYMMDD_HHMMSS[_suffix].ext"""
    ext = original_filename.rsplit(".", 1)[-1].lower() if "." in original_filename else "mp4"
    base = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    filename = f"{base}.{ext}"
    counter = 1
    media_root = get_media_root()
    while (media_root / filename).exists():
        filename = f"{base}_{counter}.{ext}"
        counter += 1
    return filename


def get_video_dimensions(filepath: Path) -> tuple[int | None, int | None, float | None]:
    """Extract video dimensions and duration using ffprobe if available."""
    try:
        import subprocess
        result = subprocess.run([
            "ffprobe", "-v", "error",
            "-select_streams", "v:0",
            "-show_entries", "stream=width,height,duration",
            "-of", "csv=p=0",
            str(filepath)
        ], capture_output=True, text=True, timeout=30)
        if result.returncode == 0 and result.stdout.strip():
            parts = result.stdout.strip().split(",")
            if len(parts) >= 3:
                return int(parts[0]), int(parts[1]), float(parts[2])
    except Exception:
        pass
    return None, None, None


# ============================================================
# Media Library (List)
# ============================================================
@bp.route("/")
@login_required
def library():
    """Media library - open to all authenticated users (drafts restricted to managers/admins)."""
    page = request.args.get("page", 1, type=int)
    search = request.args.get("search", "").strip()
    status_filter = request.args.get("status", "")
    category_filter = request.args.get("category", "")
    can_manage_media = current_user.has_permission("media:manage") or current_user.has_role("admin")

    query = Media.query

    if not can_manage_media:
        # Non-managers can only browse published videos
        query = query.filter(Media.is_published == True)
        status_filter = ""

    if search:
        query = query.filter(
            or_(
                Media.title.ilike(f"%{search}%"),
                Media.original_filename.ilike(f"%{search}%"),
                Media.description.ilike(f"%{search}%"),
            )
        )

    if category_filter:
        query = query.filter(Media.video_category == category_filter)

    if can_manage_media:
        if status_filter == "published":
            query = query.filter(Media.is_published == True)
        elif status_filter == "unpublished":
            query = query.filter(Media.is_published == False)

    media_pagination = query.order_by(desc(Media.uploaded_at)).paginate(
        page=page, per_page=20, error_out=False
    )

    return render_template(
        "media/library.html",
        media_pagination=media_pagination,
        search=search,
        status_filter=status_filter,
        category_filter=category_filter,
    )


# ============================================================
# Upload Video
# ============================================================
@bp.route("/upload", methods=["GET", "POST"])
@login_required
@require_permission("media:upload")
def upload():
    """Upload a new video file."""
    if request.method == "POST":
        current_app.logger.info(f"Upload POST received. Files: {list(request.files.keys())}, Form: {dict(request.form)}")
        if "file" not in request.files:
            current_app.logger.warning("No 'file' in request.files")
            flash("No file selected.", "error")
            return redirect(url_for("media.upload"))

        file = request.files["file"]
        current_app.logger.info(f"File: filename={file.filename}, mimetype={file.mimetype}")
        if not file or file.filename == "":
            current_app.logger.warning("Empty filename")
            flash("No file selected.", "error")
            return redirect(url_for("media.upload"))

        # Validate file
        if not allowed_file(file.filename, file.mimetype):
            current_app.logger.warning(f"Invalid file type: {file.filename}, {file.mimetype}")
            flash("Invalid file type. Allowed: MP4, WebM, OGG (video).", "error")
            return redirect(url_for("media.upload"))

        # Check file size
        file.seek(0, os.SEEK_END)
        file_size = file.tell()
        file.seek(0)
        current_app.logger.info(f"File size: {file_size}")

        if file_size > MAX_FILE_SIZE:
            current_app.logger.warning(f"File too large: {file_size} > {MAX_FILE_SIZE}")
            flash(f"File too large. Maximum size: {MAX_FILE_SIZE // (1024*1024)}MB.", "error")
            return redirect(url_for("media.upload"))

        # Generate filename and save
        filename = generate_filename(file.filename)
        media_root = get_media_root()
        filepath = media_root / filename
        current_app.logger.info(f"Saving to: {filepath}")

        try:
            file.save(str(filepath))
        except Exception as e:
            current_app.logger.error(f"File save error: {e}")
            flash("Failed to save file.", "error")
            return redirect(url_for("media.upload"))

        # Extract metadata
        width, height, duration = get_video_dimensions(filepath)
        current_app.logger.info(f"Video dimensions: {width}x{height}, duration: {duration}")

        # Create database record
        media = Media(
            filename=filename,
            original_filename=file.filename,
            title=request.form.get("title", "").strip() or None,
            description=request.form.get("description", "").strip() or None,
            video_category=request.form.get("video_category", "general"),
            mime_type=file.mimetype,
            file_format=filename.rsplit(".", 1)[-1].lower(),
            file_size=file_size,
            width=width,
            height=height,
            duration=duration,
            uploaded_by_id=current_user.id,
            is_published=request.form.get("is_published") == "1",
        )
        db.session.add(media)
        db.session.commit()
        current_app.logger.info(f"Media created: {media.id}")

        flash("Video uploaded successfully!", "success")
        return redirect(url_for("media.library"))

    return render_template("media/upload.html", max_size_mb=MAX_FILE_SIZE // (1024*1024))


# ============================================================
# Video Detail / Preview
# ============================================================
@bp.route("/<uuid:media_id>")
@login_required
def detail(media_id: uuid.UUID):
    """View video details and preview (published videos open to all logged-in users)."""
    media = db.session.get(Media, media_id)
    if not media:
        from flask import abort
        abort(404)

    if not media.is_published:
        if not (
            current_user.id == media.uploaded_by_id
            or current_user.has_permission("media:manage")
            or current_user.has_role("admin")
        ):
            from flask import abort
            abort(403)

    return render_template("media/detail.html", media=media)


# ============================================================
# Edit Video Metadata
# ============================================================
@bp.route("/<uuid:media_id>/edit", methods=["GET", "POST"])
@login_required
@require_permission("media:manage")
def edit(media_id: uuid.UUID):
    """Edit video metadata."""
    media = db.session.get(Media, media_id)
    if not media:
        from flask import abort
        abort(404)

    if request.method == "POST":
        media.title = request.form.get("title", "").strip() or None
        media.description = request.form.get("description", "").strip() or None
        media.video_category = request.form.get("video_category", "general")
        media.is_published = request.form.get("is_published") == "1"
        db.session.commit()
        flash("Video updated.", "success")
        return redirect(url_for("media.detail", media_id=media.id))

    return render_template("media/edit.html", media=media)


# ============================================================
# Delete Video
# ============================================================
@bp.route("/<uuid:media_id>/delete", methods=["POST"])
@login_required
@require_permission("media:manage")
def delete(media_id: uuid.UUID):
    """Delete a video file and its database record."""
    media = db.session.get(Media, media_id)
    if not media:
        from flask import abort
        abort(404)

    # Delete physical file
    media_root = get_media_root()
    filepath = media_root / media.filename
    if filepath.exists():
        try:
            filepath.unlink()
        except Exception as e:
            current_app.logger.error(f"File delete error: {e}")
            flash("Failed to delete file from storage.", "error")
            return redirect(url_for("media.detail", media_id=media.id))

    # Delete database record
    db.session.delete(media)
    db.session.commit()

    flash("Video deleted.", "success")
    return redirect(url_for("media.library"))


# ============================================================
# Serve Video (with Range Request Support)
# ============================================================
@bp.route("/video/<uuid:media_id>")
@login_required
def serve_video(media_id: uuid.UUID):
    """Serve video file with HTTP Range request support for seeking."""
    media = db.session.get(Media, media_id)
    if not media:
        from flask import abort
        abort(404)

    # Check authorization - unpublished videos only accessible by uploader and media coordinators/admins
    if not media.is_published:
        if not (current_user.id == media.uploaded_by_id or
                current_user.has_permission("media:manage") or
                current_user.has_role("admin")):
            from flask import abort
            abort(403)

    media_root = get_media_root()
    filepath = media_root / media.filename

    if not filepath.exists():
        from flask import abort
        abort(404)

    # Handle Range requests for video seeking
    range_header = request.headers.get("Range")
    file_size = filepath.stat().st_size

    if range_header:
        # Parse Range header: bytes=start-end
        try:
            range_match = range_header.replace("bytes=", "").split("-")
            start = int(range_match[0]) if range_match[0] else 0
            end = int(range_match[1]) if range_match[1] else file_size - 1

            # Clamp values
            start = max(0, min(start, file_size - 1))
            end = max(start, min(end, file_size - 1))
            length = end - start + 1

            # Create response with partial content
            from flask import Response

            def generate():
                with open(filepath, "rb") as f:
                    f.seek(start)
                    remaining = length
                    while remaining > 0:
                        chunk_size = min(8192, remaining)
                        chunk = f.read(chunk_size)
                        if not chunk:
                            break
                        remaining -= len(chunk)
                        yield chunk

            response = Response(
                generate(),
                206,
                mimetype=media.mime_type,
                direct_passthrough=True,
            )
            response.headers.add("Content-Range", f"bytes {start}-{end}/{file_size}")
            response.headers.add("Accept-Ranges", "bytes")
            response.headers.add("Content-Length", str(length))
            return response
        except Exception:
            pass  # Fall through to full file serving

    # Full file response
    response = send_file(
        str(filepath),
        mimetype=media.mime_type,
        as_attachment=False,
        download_name=media.original_filename,
    )
    response.headers.add("Accept-Ranges", "bytes")
    response.headers.add("Content-Length", str(file_size))
    return response


# ============================================================
# API: Check upload status (for AJAX uploads)
# ============================================================
@bp.route("/api/upload-status", methods=["POST"])
@login_required
@require_permission("media:upload")
def upload_status():
    """API endpoint to check upload status (for future chunked uploads)."""
    return jsonify({"status": "ok"})


# ============================================================
# Media Thumbnail/Preview Image (placeholder)
# ============================================================
@bp.route("/thumbnail/<uuid:media_id>")
@login_required
def thumbnail(media_id: uuid.UUID):
    """Serve video thumbnail (placeholder - returns SVG for now)."""
    media = db.session.get(Media, media_id)
    if not media:
        from flask import abort
        abort(404)

    from html import escape as html_escape
    safe_label = html_escape(media.title or media.original_filename)
    if len(safe_label) > 36:
        safe_label = safe_label[:33] + "..."
    # Return a clean SVG placeholder (no overlap, XSS-safe)
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="320" height="180" viewBox="0 0 320 180">
        <defs>
          <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stop-color="#1e293b"/>
            <stop offset="100%" stop-color="#0f172a"/>
          </linearGradient>
        </defs>
        <rect width="320" height="180" fill="url(#bg)"/>
        <circle cx="160" cy="78" r="24" fill="rgba(255,255,255,0.12)" stroke="rgba(255,255,255,0.4)" stroke-width="2"/>
        <polygon points="153,67 153,89 173,78" fill="#ffffff"/>
        <text x="160" y="132" font-family="Inter, Segoe UI, sans-serif" font-size="12" fill="rgba(255,255,255,0.85)" text-anchor="middle">
            {safe_label}
        </text>
    </svg>'''
    from flask import Response
    return Response(svg, mimetype="image/svg+xml")