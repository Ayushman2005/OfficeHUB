"""Branded transactional HTML email templates and async EmailJS / SMTP delivery for OfficeHub."""

from __future__ import annotations

import asyncio
import html
import re
import smtplib
from datetime import datetime, timezone
from email.message import EmailMessage
from typing import Any

import httpx

from app.core.config import Settings, get_settings
from app.core.logging import get_logger

logger = get_logger("officehub.email")

_HEADER_NEWLINE_RE = re.compile(r"[\r\n]+")


def _clean_header(value: str) -> str:
    return _HEADER_NEWLINE_RE.sub(" ", value).strip()


def _summarize_user_agent(user_agent: str) -> str:
    ua = _HEADER_NEWLINE_RE.sub(" ", user_agent or "").strip()
    if not ua or ua.lower() == "unknown":
        return "Web Browser"
    lower = ua.lower()

    browser = None
    if "edg/" in lower:
        browser = "Microsoft Edge"
    elif "opr/" in lower or "opera" in lower:
        browser = "Opera"
    elif "chrome/" in lower and "chromium" not in lower:
        browser = "Google Chrome"
    elif "firefox/" in lower:
        browser = "Mozilla Firefox"
    elif "safari/" in lower and "chrome/" not in lower:
        browser = "Safari"
    elif "python-httpx" in lower or "curl/" in lower:
        browser = "API Client"

    os_name = None
    if "windows" in lower:
        os_name = "Windows"
    elif "iphone" in lower or "ipad" in lower:
        os_name = "iOS"
    elif "android" in lower:
        os_name = "Android"
    elif "mac os" in lower or "macintosh" in lower:
        os_name = "macOS"
    elif "linux" in lower:
        os_name = "Linux"

    if browser and os_name:
        return f"{browser} on {os_name}"
    if browser:
        return browser
    return ua[:72] + ("..." if len(ua) > 72 else "")


def _format_provider_label(auth_provider: str) -> str:
    labels = {
        "local": "Email & Password",
        "firebase-google": "Google Sign-In",
        "google": "Google OAuth",
    }
    return labels.get(auth_provider, auth_provider.replace("-", " ").title())


def render_officehub_email_html(
    *,
    badge: str,
    title: str,
    greeting: str,
    intro: str,
    cta_label: str,
    cta_url: str,
    details: list[tuple[str, str]] | None = None,
    footer_note: str = "",
    frontend_url: str = "http://localhost:5173",
) -> str:
    """Render an inline-styled B&W OfficeHub email matching the web app's monochrome UI."""
    esc_badge = html.escape(badge, quote=True)
    esc_title = html.escape(title, quote=True)
    esc_greeting = html.escape(greeting, quote=True)
    esc_intro = html.escape(intro, quote=True)
    esc_cta_label = html.escape(cta_label, quote=True)
    esc_cta_url = html.escape(cta_url, quote=True)
    esc_footer_note = html.escape(footer_note, quote=True)
    esc_settings_url = html.escape(f"{frontend_url.rstrip('/')}/settings", quote=True)

    detail_rows_html = ""
    if details:
        rows = []
        for idx, (label, val) in enumerate(details):
            border_css = "border-top:1px solid #e4e4e7;" if idx > 0 else ""
            if label:
                rows.append(
                    f"<tr>"
                    f'<td style="{border_css}padding:10px 14px;font-size:12px;font-weight:500;'
                    f'color:#52525b;width:36%;vertical-align:top;">{html.escape(label, quote=True)}</td>'
                    f'<td style="{border_css}padding:10px 14px;font-size:12px;font-weight:600;'
                    f"color:#09090b;font-family:'JetBrains Mono',Consolas,Monaco,monospace;"
                    f'word-break:break-word;text-align:right;">{html.escape(val, quote=True)}</td>'
                    f"</tr>"
                )
            else:
                rows.append(
                    f"<tr>"
                    f'<td colspan="2" style="{border_css}padding:14px 16px;font-size:13px;line-height:1.6;'
                    f'color:#52525b;">{html.escape(val, quote=True)}</td>'
                    f"</tr>"
                )
        detail_rows_html = (
            '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" '
            'style="margin:20px 0 24px 0;background-color:#f4f4f5;border:1px solid #e4e4e7;'
            'border-radius:14px;border-collapse:separate;overflow:hidden;">'
            + "".join(rows)
            + "</table>"
        )

    security_note_html = ""
    if esc_footer_note:
        security_note_html = (
            f'<p style="margin:22px 0 0 0;padding:14px 16px;background-color:#fafafa;'
            f'border:1px solid #e4e4e7;border-radius:12px;font-size:12px;line-height:1.55;'
            f'color:#52525b;">{esc_footer_note} '
            f'<a href="{esc_settings_url}" style="color:#09090b;font-weight:600;'
            f'text-decoration:underline;">Review Security Settings</a>.</p>'
        )

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <title>{esc_title}</title>
</head>
<body style="margin:0;padding:0;background-color:#f4f4f5;font-family:'Inter',-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#09090b;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color:#f4f4f5;padding:32px 16px;">
    <tr>
      <td align="center">
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:560px;background-color:#ffffff;border:1px solid #e4e4e7;border-radius:20px;overflow:hidden;">
          <!-- Monochrome Brand Header (matches OfficeHub Dashboard Banner) -->
          <tr>
            <td style="background-color:#09090b;padding:28px 32px;border-bottom:1px solid #27272a;">
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
                <tr>
                  <td style="vertical-align:middle;">
                    <span style="display:inline-block;background-color:#ffffff;color:#09090b;font-family:'Fraunces',Georgia,'Times New Roman',serif;font-size:16px;font-weight:800;letter-spacing:-0.06em;line-height:1;padding:8px 11px;border-radius:10px;vertical-align:middle;">OH</span>
                    <span style="display:inline-block;margin-left:12px;vertical-align:middle;">
                      <span style="display:block;font-family:'Fraunces',Georgia,'Times New Roman',serif;font-size:22px;font-weight:700;letter-spacing:-0.025em;line-height:1.1;color:#ffffff;">Officehub</span>
                      <span style="display:block;margin-top:3px;font-size:9px;font-weight:600;letter-spacing:0.2em;text-transform:uppercase;color:#a1a1aa;">Productivity Suite</span>
                    </span>
                  </td>
                  <td align="right" style="vertical-align:middle;">
                    <span style="display:inline-block;border:1px solid rgba(255,255,255,0.22);background-color:rgba(255,255,255,0.08);border-radius:999px;padding:5px 11px;font-size:11px;font-weight:600;color:#fafafa;letter-spacing:0.02em;">{esc_badge}</span>
                  </td>
                </tr>
              </table>
            </td>
          </tr>

          <!-- Main Card Body -->
          <tr>
            <td style="padding:32px;">
              <h1 style="margin:0 0 8px 0;font-size:22px;font-weight:700;letter-spacing:-0.02em;line-height:1.25;color:#09090b;">{esc_title}</h1>
              <p style="margin:0 0 14px 0;font-size:14px;font-weight:600;color:#09090b;">{esc_greeting}</p>
              <p style="margin:0;font-size:14px;line-height:1.6;color:#52525b;">{esc_intro}</p>

              {detail_rows_html}

              <table role="presentation" cellspacing="0" cellpadding="0">
                <tr>
                  <td style="border-radius:12px;background-color:#09090b;">
                    <a href="{esc_cta_url}" style="display:inline-block;padding:12px 22px;font-size:13px;font-weight:600;color:#ffffff;text-decoration:none;border-radius:12px;">{esc_cta_label} &rarr;</a>
                  </td>
                </tr>
              </table>

              {security_note_html}
            </td>
          </tr>

          <!-- Minimal Footer -->
          <tr>
            <td style="padding:18px 32px;background-color:#fafafa;border-top:1px solid #e4e4e7;">
              <p style="margin:0;font-size:11px;line-height:1.5;color:#71717a;">
                Sent automatically by <strong style="color:#09090b;">Officehub</strong> &middot; All-in-One Document, Media &amp; Productivity Workspace.
              </p>
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""


def build_sign_in_email(
    *,
    to_email: str,
    full_name: str,
    auth_provider: str,
    ip_address: str,
    user_agent: str,
    signed_in_at: datetime,
    settings: Settings,
) -> tuple[str, str, str]:
    """Build subject, plain-text body, and simple OfficeHub welcome/sign-in HTML email."""
    del auth_provider, ip_address, user_agent, signed_in_at  # kept in signature for caller parity
    display_name = full_name.strip() or to_email.split("@")[0]
    dashboard_url = f"{settings.FRONTEND_URL.rstrip('/')}/dashboard"
    settings_url = f"{settings.FRONTEND_URL.rstrip('/')}/settings"
    about_text = (
        "OfficeHub is an all-in-one productivity suite for everyday PDF, image, document, "
        "spreadsheet, file management, media, and workspace tasks—unified in one clean interface."
    )

    subject = "Welcome to OfficeHub"
    text_body = (
        f"Welcome, {display_name}\n\n"
        "You have signed in to OfficeHub successfully. Your workspace is ready.\n\n"
        f"About OfficeHub:\n{about_text}\n\n"
        f"Open OfficeHub: {dashboard_url}\n"
        f"If this wasn't you, review your Security Settings: {settings_url}\n"
    )
    html_body = render_officehub_email_html(
        badge="Welcome",
        title="You signed in to OfficeHub",
        greeting=f"Welcome, {display_name}",
        intro="You have signed in to OfficeHub successfully. Your workspace and tools are ready whenever you need them.",
        cta_label="Open OfficeHub",
        cta_url=dashboard_url,
        details=[
            ("", f"About OfficeHub: {about_text}"),
        ],
        footer_note="If this wasn't you, please check your account under",
        frontend_url=settings.FRONTEND_URL,
    )
    return subject, text_body, html_body


def _send_email_sync(
    to_email: str,
    subject: str,
    text_body: str,
    settings: Settings,
    html_body: str | None = None,
) -> bool:
    """Dispatch multipart email via SMTP (SSL 465 or STARTTLS) when configured."""
    if not settings.smtp_enabled:
        return False

    msg = EmailMessage()
    msg["Subject"] = _clean_header(subject)
    msg["From"] = _clean_header(settings.SMTP_FROM_EMAIL)
    msg["To"] = _clean_header(to_email)
    msg.set_content(text_body)
    if html_body:
        msg.add_alternative(html_body, subtype="html")

    if settings.SMTP_PORT == 465:
        with smtplib.SMTP_SSL(settings.SMTP_HOST, settings.SMTP_PORT, timeout=10) as smtp:
            if settings.SMTP_USER:
                smtp.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            smtp.send_message(msg)
    else:
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=10) as smtp:
            smtp.ehlo()
            if smtp.has_extn("starttls"):
                smtp.starttls()
                smtp.ehlo()
            if settings.SMTP_USER:
                smtp.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            smtp.send_message(msg)
    return True


async def _send_via_emailjs_async(
    *,
    to_email: str,
    subject: str,
    text_body: str,
    settings: Settings,
    html_body: str | None = None,
    template_params: dict[str, Any] | None = None,
) -> bool:
    """Send transactional email via EmailJS REST API v1.0 strictly from the backend."""
    if not settings.emailjs_enabled:
        return False

    clean_recipient = _clean_header(to_email)
    clean_subject = _clean_header(subject)
    merged_params: dict[str, Any] = {
        "to_email": clean_recipient,
        "email": clean_recipient,
        "user_email": clean_recipient,
        "recipient_email": clean_recipient,
        "recipient": clean_recipient,
        "subject": clean_subject,
        "title": clean_subject,
        "message": text_body,
        "html_content": html_body or text_body,
        "app_name": settings.APP_NAME,
        "from_name": settings.APP_NAME,
    }
    if template_params:
        merged_params.update(template_params)

    payload: dict[str, Any] = {
        "service_id": settings.EMAILJS_SERVICE_ID.strip(),
        "template_id": settings.EMAILJS_TEMPLATE_ID.strip(),
        "user_id": settings.EMAILJS_PUBLIC_KEY.strip(),
        "template_params": merged_params,
    }
    if settings.EMAILJS_PRIVATE_KEY.strip():
        payload["accessToken"] = settings.EMAILJS_PRIVATE_KEY.strip()

    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.post(
            settings.EMAILJS_API_URL,
            json=payload,
            headers={"Content-Type": "application/json"},
        )
        resp.raise_for_status()
    return True


async def send_email_async(
    to_email: str,
    subject: str,
    text_body: str,
    settings: Settings | None = None,
    html_body: str | None = None,
    template_params: dict[str, Any] | None = None,
) -> bool:
    """Send transactional email via EmailJS server API (preferred when configured) or SMTP without failing callers."""
    cfg = settings or get_settings()
    if not cfg.email_delivery_enabled:
        return False

    if cfg.emailjs_enabled:
        try:
            sent = await _send_via_emailjs_async(
                to_email=to_email,
                subject=subject,
                text_body=text_body,
                settings=cfg,
                html_body=html_body,
                template_params=template_params,
            )
            if sent:
                logger.info(
                    "Transactional email dispatched via EmailJS",
                    extra={"extra_data": {"subject": _clean_header(subject)}},
                )
                return True
        except Exception as exc:
            detail = str(exc)[:240]
            if isinstance(exc, httpx.HTTPStatusError):
                detail = f"HTTP {exc.response.status_code}: {exc.response.text[:180]}"
            logger.warning(
                "EmailJS dispatch failed",
                extra={"extra_data": {"error_type": type(exc).__name__, "detail": detail}},
            )

    if cfg.smtp_enabled:
        try:
            sent = await asyncio.to_thread(_send_email_sync, to_email, subject, text_body, cfg, html_body)
            if sent:
                logger.info(
                    "Transactional email dispatched via SMTP",
                    extra={"extra_data": {"subject": _clean_header(subject)}},
                )
            return sent
        except Exception as exc:
            logger.warning(
                "SMTP dispatch failed",
                extra={"extra_data": {"error_type": type(exc).__name__, "detail": str(exc)[:240]}},
            )
            return False

    return False


async def send_sign_in_notification(
    *,
    to_email: str,
    full_name: str,
    auth_provider: str,
    ip_address: str,
    user_agent: str,
    signed_in_at: datetime,
    settings: Settings | None = None,
) -> bool:
    """Render and dispatch the OfficeHub sign-in confirmation email."""
    cfg = settings or get_settings()
    if not cfg.email_delivery_enabled:
        logger.info(
            "Sign-in confirmation email skipped (neither EmailJS nor SMTP configured)",
            extra={"extra_data": {"auth_provider": auth_provider}},
        )
        return False

    subject, text_body, html_body = build_sign_in_email(
        to_email=to_email,
        full_name=full_name,
        auth_provider=auth_provider,
        ip_address=ip_address,
        user_agent=user_agent,
        signed_in_at=signed_in_at,
        settings=cfg,
    )
    display_name = full_name.strip() or to_email.split("@")[0]
    method_label = _format_provider_label(auth_provider)
    client_label = _summarize_user_agent(user_agent)
    utc_dt = signed_in_at.astimezone(timezone.utc) if signed_in_at.tzinfo else signed_in_at.replace(tzinfo=timezone.utc)
    timestamp_label = utc_dt.strftime("%Y-%m-%d %H:%M:%S UTC")
    dashboard_url = f"{cfg.FRONTEND_URL.rstrip('/')}/dashboard"
    settings_url = f"{cfg.FRONTEND_URL.rstrip('/')}/settings"

    template_params = {
        "to_email": _clean_header(to_email),
        "to_name": display_name,
        "user_name": display_name,
        "badge": "Sign-In Alert",
        "title": "You signed in to OfficeHub",
        "auth_method": method_label,
        "signin_method": method_label,
        "signed_in_at": timestamp_label,
        "ip_address": ip_address or "Unknown",
        "device": client_label,
        "client": client_label,
        "dashboard_url": dashboard_url,
        "settings_url": settings_url,
        "action_url": dashboard_url,
    }
    return await send_email_async(
        to_email,
        subject,
        text_body,
        cfg,
        html_body=html_body,
        template_params=template_params,
    )
