"""SMTP email delivery service backed by EmailOutbox."""
from __future__ import annotations

import json
import smtplib
import ssl
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import formataddr
from uuid import UUID

from flask import current_app, render_template, url_for

from app.extensions import db
from app.models.email_outbox import EmailOutbox, EmailStatus


def parse_addresses(raw: str | None) -> list[str]:
    """Parse a JSON-encoded or comma-separated recipient string into a list."""
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [str(a).strip() for a in parsed if str(a).strip()]
    except (TypeError, ValueError):
        pass
    return [a.strip() for a in raw.split(",") if a.strip()]


def _parse_addresses(raw: str | None) -> list[str]:
    return parse_addresses(raw)


def get_security_email_for_office(sg_office: str | None) -> str:
    """Return configured Security recipient email for the given office."""
    cfg = current_app.config["APP_CONFIG"].interpreter
    office = (sg_office or "").strip().lower()
    if office == "chennai":
        return cfg.security_chennai_to
    return cfg.security_bengaluru_to


def send_outbox_email(outbox: EmailOutbox, timeout: int = 15) -> bool:
    """Attempt SMTP delivery for an EmailOutbox record. Returns True on success."""
    mail_cfg = current_app.config["APP_CONFIG"].mail

    to_list = parse_addresses(outbox.to_addresses)
    cc_list = parse_addresses(outbox.cc_addresses)
    bcc_list = parse_addresses(outbox.bcc_addresses)
    all_recipients = list(dict.fromkeys(to_list + cc_list + bcc_list))

    outbox.attempts = (outbox.attempts or 0) + 1
    outbox.last_attempt_at = datetime.now(timezone.utc)

    if not all_recipients:
        outbox.status = EmailStatus.FAILED
        outbox.smtp_response = "No recipient addresses provided."
        return False

    msg = EmailMessage()
    msg["From"] = formataddr((mail_cfg.from_name, mail_cfg.from_address))
    msg["To"] = ", ".join(to_list)
    if cc_list:
        msg["Cc"] = ", ".join(cc_list)
    msg["Subject"] = outbox.subject
    msg.set_content(outbox.body_text)
    if outbox.body_html:
        msg.add_alternative(outbox.body_html, subtype="html")

    try:
        if mail_cfg.use_ssl:
            ctx = ssl.create_default_context()
            server = smtplib.SMTP_SSL(mail_cfg.host, mail_cfg.port, timeout=timeout, context=ctx)
        else:
            server = smtplib.SMTP(mail_cfg.host, mail_cfg.port, timeout=timeout)
        with server:
            server.ehlo()
            if mail_cfg.use_tls and not mail_cfg.use_ssl:
                ctx = ssl.create_default_context()
                server.starttls(context=ctx)
                server.ehlo()
            if mail_cfg.username:
                server.login(mail_cfg.username, mail_cfg.password)
            refused = server.send_message(msg, to_addrs=all_recipients)
            if refused:
                outbox.status = EmailStatus.FAILED
                outbox.smtp_response = f"Refused recipients: {refused}"
                return False
        outbox.status = EmailStatus.SENT
        outbox.sent_at = datetime.now(timezone.utc)
        outbox.smtp_response = f"250 OK (accepted by {mail_cfg.host}:{mail_cfg.port})"
        return True
    except Exception as exc:
        outbox.status = EmailStatus.FAILED
        outbox.smtp_response = f"{type(exc).__name__}: {exc}"
        current_app.logger.warning("SMTP send failed for %s: %s", outbox.idempotency_key, exc)
        return False


def queue_and_send_email(
    *,
    idempotency_key: str,
    template_name: str,
    to_addresses: list[str],
    subject: str,
    body_text: str,
    body_html: str | None = None,
    cc_addresses: list[str] | None = None,
    related_request_id: UUID | None = None,
    sent_by_id: UUID | None = None,
    allow_resend: bool = False,
) -> tuple[EmailOutbox, bool]:
    """Create (or reuse by idempotency_key) an EmailOutbox row and send via SMTP.

    Returns (outbox, was_duplicate_skipped).
    """
    existing = db.session.query(EmailOutbox).filter_by(idempotency_key=idempotency_key).first()
    if existing and existing.status == EmailStatus.SENT and not allow_resend:
        return existing, True

    if existing:
        outbox = existing
        outbox.to_addresses = json.dumps(to_addresses)
        outbox.cc_addresses = json.dumps(cc_addresses) if cc_addresses else None
        outbox.subject = subject
        outbox.body_text = body_text
        outbox.body_html = body_html
    else:
        outbox = EmailOutbox(
            idempotency_key=idempotency_key,
            template_name=template_name,
            to_addresses=json.dumps(to_addresses),
            cc_addresses=json.dumps(cc_addresses) if cc_addresses else None,
            subject=subject,
            body_text=body_text,
            body_html=body_html,
            status=EmailStatus.PENDING,
            related_request_id=related_request_id,
            sent_by_id=sent_by_id,
        )
        db.session.add(outbox)
        db.session.flush()

    send_outbox_email(outbox)
    return outbox, False


def send_new_interpreter_notification(req, *, sent_by_id: UUID | None = None) -> tuple[EmailOutbox, bool]:
    """Send internal notification to the Interpreter Coordination Team for a new request."""
    cfg = current_app.config["APP_CONFIG"].interpreter
    detail = req.interpreter_detail
    to_addrs = [cfg.coordination_to]
    try:
        request_url = url_for("interpreter.detail", request_id=req.id, _external=True)
    except RuntimeError:
        request_url = None

    ctx = {
        "req": req,
        "detail": detail,
        "employee": req.subject,
        "requester": req.requester,
        "request_url": request_url,
    }
    subject = f"[{req.public_ref}] New Interpreter Request — {detail.meeting_title}"
    body_html = render_template("emails/interpreter_new_request.html", **ctx)
    body_text = render_template("emails/interpreter_new_request.txt", **ctx)
    return queue_and_send_email(
        idempotency_key=f"interpreter-new-{req.id}",
        template_name="interpreter_new_request",
        to_addresses=to_addrs,
        subject=subject,
        body_text=body_text,
        body_html=body_html,
        related_request_id=req.id,
        sent_by_id=sent_by_id,
    )


def send_vshesh_request_email(req, *, sent_by_id: UUID | None = None) -> tuple[EmailOutbox, bool]:
    """Send interpreter booking request email to the single configured V-Shesh address."""
    cfg = current_app.config["APP_CONFIG"].interpreter
    detail = req.interpreter_detail
    to_addrs = [cfg.vshesh_to]
    cc_addrs = [a.strip() for a in cfg.vshesh_cc.split(",") if a.strip()]

    ctx = {
        "req": req,
        "detail": detail,
        "employee": req.subject,
        "requester": req.requester,
    }
    subject = f"[{req.public_ref}] Interpreter Request ({detail.sg_office.value.title()}, {detail.meeting_mode.value.title()}) — {detail.meeting_title}"
    body_html = render_template("emails/interpreter_vshesh_request.html", **ctx)
    body_text = render_template("emails/interpreter_vshesh_request.txt", **ctx)
    return queue_and_send_email(
        idempotency_key=f"vshesh-{req.id}",
        template_name="vshesh_dispatch",
        to_addresses=to_addrs,
        cc_addresses=cc_addrs or None,
        subject=subject,
        body_text=body_text,
        body_html=body_html,
        related_request_id=req.id,
        sent_by_id=sent_by_id,
    )


def send_gatepass_request_email(req, *, sent_by_id: UUID | None = None) -> tuple[EmailOutbox, bool]:
    """Send offline Security gate-pass request email (auto-routed by office, CC V-Shesh)."""
    cfg = current_app.config["APP_CONFIG"].interpreter
    detail = req.interpreter_detail
    office_key = detail.sg_office.value
    security_to = get_security_email_for_office(office_key)
    cc_addrs = [cfg.vshesh_to] if cfg.vshesh_to else []

    ctx = {
        "req": req,
        "detail": detail,
        "employee": req.subject,
        "requester": req.requester,
        "vshesh_email": cfg.vshesh_to,
    }
    subject = f"[{req.public_ref}] Security Gate-Pass Request ({office_key.title()}) — {detail.meeting_date.strftime('%Y-%m-%d')}"
    body_html = render_template("emails/interpreter_gatepass_request.html", **ctx)
    body_text = render_template("emails/interpreter_gatepass_request.txt", **ctx)
    return queue_and_send_email(
        idempotency_key=f"gatepass-{req.id}",
        template_name=f"security_gatepass_{office_key}",
        to_addresses=[security_to],
        cc_addresses=cc_addrs or None,
        subject=subject,
        body_text=body_text,
        body_html=body_html,
        related_request_id=req.id,
        sent_by_id=sent_by_id,
    )
