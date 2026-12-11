"""Tests for Firebase Google Sign-In authentication (registration, login, linking, and rejection)."""

from __future__ import annotations

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_firebase_google_config_and_auth_flows(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import get_settings

    # Explicitly test disabled state even when root .env has Firebase configured
    monkeypatch.setenv("FIREBASE_PROJECT_ID", "")
    monkeypatch.setenv("FIREBASE_API_KEY", "")
    get_settings.cache_clear()

    cfg_off = await client.get("/api/v1/auth/firebase/config")
    assert cfg_off.status_code == 200
    assert cfg_off.json()["enabled"] is False

    # Configure Firebase public settings
    monkeypatch.setenv("FIREBASE_PROJECT_ID", "officehub-test-proj")
    monkeypatch.setenv("FIREBASE_API_KEY", "test-firebase-api-key")
    get_settings.cache_clear()

    cfg_on = await client.get("/api/v1/auth/firebase/config")
    assert cfg_on.status_code == 200
    assert cfg_on.json()["enabled"] is True
    assert cfg_on.json()["config"]["projectId"] == "officehub-test-proj"

    # Mock Google's RS256 Firebase ID token verifier for deterministic unit testing
    fake_claims = {
        "sub": "firebase-uid-12345",
        "email": "firebase.user@example.com",
        "email_verified": True,
        "name": "Firebase User",
        "picture": "https://example.com/avatar.png",
    }
    captured_skew: list[int] = []

    def _mock_verify(token: str, _req: object, audience: str | None = None, clock_skew_in_seconds: int = 0):
        captured_skew.append(clock_skew_in_seconds)
        if token == "valid-firebase-id-token-000000" and audience == "officehub-test-proj":
            return fake_claims
        raise ValueError("bad token")

    monkeypatch.setattr(
        "app.services.auth_service.google_id_token.verify_firebase_token",
        _mock_verify,
    )

    # 1. Register via Firebase Google Sign-In (creates verified new user)
    reg_res = await client.post(
        "/api/v1/auth/firebase/google",
        json={"id_token": "valid-firebase-id-token-000000", "mode": "register"},
    )
    assert reg_res.status_code == 200
    assert captured_skew[-1] == 60
    reg_body = reg_res.json()
    assert reg_body["is_new_user"] is True
    assert reg_body["user"]["email"] == "firebase.user@example.com"
    assert reg_body["user"]["auth_provider"] == "firebase-google"
    assert reg_body["user"]["email_verified"] is True
    assert reg_body["access_token"]

    # 2. Subsequent login via Firebase Google Sign-In returns existing user (is_new_user=False)
    login_res = await client.post(
        "/api/v1/auth/firebase/google",
        json={"id_token": "valid-firebase-id-token-000000", "mode": "login"},
    )
    assert login_res.status_code == 200
    assert login_res.json()["is_new_user"] is False
    assert login_res.json()["user"]["id"] == reg_body["user"]["id"]

    # 3. Invalid token rejected cleanly with 401
    bad_res = await client.post(
        "/api/v1/auth/firebase/google",
        json={"id_token": "invalid-firebase-id-token-000", "mode": "login"},
    )
    assert bad_res.status_code == 401

    # 4. Unverified email rejected cleanly with 401
    fake_claims["email_verified"] = False
    unverified_res = await client.post(
        "/api/v1/auth/firebase/google",
        json={"id_token": "valid-firebase-id-token-000000", "mode": "login"},
    )
    assert unverified_res.status_code == 401
    get_settings.cache_clear()
