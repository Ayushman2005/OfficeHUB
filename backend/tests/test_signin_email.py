"""Tests for OfficeHub branded sign-in confirmation email templates and delivery."""

from __future__ import annotations

import smtplib
from datetime import datetime, timezone
from typing import Any

import pytest
from httpx import AsyncClient

from app.core.config import Settings, get_settings
from app.services import email_service


def test_build_sign_in_email_officehub_design_and_escaping() -> None:
    cfg = Settings(_env_file=None, FRONTEND_URL="https://officehub.example.com")
    subject, text_body, html_body = email_service.build_sign_in_email(
        to_email="alex@example.com",
        full_name='<script>alert("xss")</script>',
        auth_provider="firebase-google",
        ip_address="203.0.113.42",
        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
        signed_in_at=datetime(2026, 12, 12, 14, 0, 0, tzinfo=timezone.utc),
        settings=cfg,
    )

    assert "OfficeHub" in subject
    assert "Officehub" in html_body
    assert "OH" in html_body
    assert "#09090b" in html_body
    assert "#f4f4f5" in html_body
    assert "You signed in to OfficeHub" in html_body
    assert "About OfficeHub:" in html_body
    assert "https://officehub.example.com/dashboard" in html_body
    assert "<script>" not in html_body
    assert "&lt;script&gt;alert" in html_body
    assert "About OfficeHub:" in text_body


@pytest.mark.asyncio
async def test_login_and_firebase_google_dispatch_sign_in_email(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent_messages: list[dict[str, Any]] = []

    def _capture_send(
        to_email: str,
        subject: str,
        text_body: str,
        settings: Settings,
        html_body: str | None = None,
    ) -> bool:
        sent_messages.append(
            {
                "to_email": to_email,
                "subject": subject,
                "text_body": text_body,
                "html_body": html_body,
                "from_email": settings.SMTP_FROM_EMAIL,
            }
        )
        return True

    monkeypatch.setenv("SMTP_HOST", "smtp.officehub.test")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_FROM_EMAIL", "no-reply@officehub.test")
    monkeypatch.setenv("FIREBASE_PROJECT_ID", "officehub-test")
    monkeypatch.setenv("FIREBASE_API_KEY", "test-firebase-api-key")
    get_settings.cache_clear()
    monkeypatch.setattr(email_service, "_send_email_sync", _capture_send)

    # 1. Register local user then sign in via /auth/login
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": "mailer@example.com", "password": "Password123!", "full_name": "Mailer User"},
    )
    assert reg.status_code == 201
    client.cookies.clear()

    login = await client.post(
        "/api/v1/auth/login",
        headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X) Firefox/132.0"},
        json={"email": "mailer@example.com", "password": "Password123!"},
    )
    assert login.status_code == 200

    signin_msgs = [m for m in sent_messages if "OfficeHub" in m["subject"] and "Verify" not in m["subject"]]
    assert len(signin_msgs) == 1
    assert signin_msgs[0]["to_email"] == "mailer@example.com"
    assert "About OfficeHub:" in signin_msgs[0]["html_body"]
    assert "Welcome, Mailer User" in signin_msgs[0]["html_body"]
    assert "You have signed in to OfficeHub successfully." in signin_msgs[0]["text_body"]

    # 2. Sign in via Firebase Google
    from app.services import auth_service

    monkeypatch.setattr(
        auth_service.google_id_token,
        "verify_firebase_token",
        lambda token, req, audience=None, clock_skew_in_seconds=None: {
            "sub": "fb_uid_mail",
            "email": "fbmailer@example.com",
            "email_verified": True,
            "name": "Firebase Mailer",
        },
    )
    fb_resp = await client.post("/api/v1/auth/firebase/google", json={"id_token": "fake-firebase-id-token-for-unit-test"})
    assert fb_resp.status_code == 200

    fb_msgs = [m for m in sent_messages if m["to_email"] == "fbmailer@example.com"]
    assert len(fb_msgs) == 1
    assert "Welcome, Firebase Mailer" in fb_msgs[0]["html_body"]


@pytest.mark.asyncio
async def test_smtp_failure_is_non_fatal_on_login(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SMTP_HOST", "smtp.unreachable.invalid")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_FROM_EMAIL", "no-reply@officehub.test")
    get_settings.cache_clear()

    class _BrokenSMTP:
        def __init__(self, *args: object, **kwargs: object) -> None:
            raise OSError("SMTP unreachable")

    monkeypatch.setattr(smtplib, "SMTP", _BrokenSMTP)

    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": "resilient@example.com", "password": "Password123!", "full_name": "Resilient"},
    )
    assert reg.status_code == 201
    client.cookies.clear()

    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "resilient@example.com", "password": "Password123!"},
    )
    assert login.status_code == 200
    assert login.json()["user"]["email"] == "resilient@example.com"


@pytest.mark.asyncio
async def test_emailjs_server_dispatch_and_error_resilience(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import httpx

    captured_requests: list[dict[str, Any]] = []
    should_fail = {"flag": False}

    class _FakeResponse:
        status_code = 200
        text = "OK"

        def raise_for_status(self) -> None:
            if should_fail["flag"]:
                req = httpx.Request("POST", "https://api.emailjs.com/api/v1.0/email/send")
                raise httpx.HTTPStatusError("Bad Gateway", request=req, response=httpx.Response(502, text="Bad Gateway"))

    class _FakeAsyncClient:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        async def __aenter__(self) -> _FakeAsyncClient:
            return self

        async def __aexit__(self, *args: object) -> None:
            return None

        async def post(self, url: str, *, json: dict[str, Any], headers: dict[str, str]) -> _FakeResponse:
            captured_requests.append({"url": url, "json": json, "headers": headers})
            return _FakeResponse()

    monkeypatch.setenv("EMAILJS_SERVICE_ID", "service_officehub")
    monkeypatch.setenv("EMAILJS_TEMPLATE_ID", "template_signin")
    monkeypatch.setenv("EMAILJS_PUBLIC_KEY", "pub_key_123")
    monkeypatch.setenv("EMAILJS_PRIVATE_KEY", "priv_key_secret_456")
    get_settings.cache_clear()
    monkeypatch.setattr(email_service.httpx, "AsyncClient", _FakeAsyncClient)

    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": "ejs_user@example.com", "password": "Password123!", "full_name": "EJS User"},
    )
    assert reg.status_code == 201
    client.cookies.clear()

    login = await client.post(
        "/api/v1/auth/login",
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Edg/131.0"},
        json={"email": "ejs_user@example.com", "password": "Password123!"},
    )
    assert login.status_code == 200

    signin_reqs = [r for r in captured_requests if r["json"]["template_params"].get("badge") == "Sign-In Alert"]
    assert len(signin_reqs) == 1
    body = signin_reqs[0]["json"]
    assert signin_reqs[0]["url"] == "https://api.emailjs.com/api/v1.0/email/send"
    assert body["service_id"] == "service_officehub"
    assert body["template_id"] == "template_signin"
    assert body["user_id"] == "pub_key_123"
    assert body["accessToken"] == "priv_key_secret_456"
    assert body["template_params"]["to_email"] == "ejs_user@example.com"
    assert body["template_params"]["device"] == "Microsoft Edge on Windows"
    assert "Officehub" in body["template_params"]["html_content"]

    # Non-fatal when EmailJS returns 5xx error
    should_fail["flag"] = True
    client.cookies.clear()
    login2 = await client.post(
        "/api/v1/auth/login",
        json={"email": "ejs_user@example.com", "password": "Password123!"},
    )
    assert login2.status_code == 200
