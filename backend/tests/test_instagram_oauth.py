import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.secrets import decrypt_secret
from app.main import app
from app.models.channel_credential import ChannelCredential
from app.models.oauth_state import OAuthState
from app.services import instagram_oauth_service


def _register_with_org(client: TestClient, prefix: str, org_name: str) -> tuple[str, str]:
    email = f"{prefix}-{uuid.uuid4().hex[:8]}@example.com"
    res = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": f"{prefix.title()} User",
            "password": "StrongPassword123!",
            "organization_name": org_name,
        },
    )
    assert res.status_code == 201
    return email, res.json()["organizations"][0]["id"]


class _MockResponse:
    def __init__(self, status_code: int, payload: dict) -> None:
        self.status_code = status_code
        self._payload = payload

    def json(self) -> dict:
        return self._payload


class _MockAsyncClient:
    def __init__(self, *args, **kwargs) -> None:
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def post(self, url: str, data: dict | None = None, **kwargs):
        assert url == instagram_oauth_service.INSTAGRAM_SHORT_TOKEN_URL
        return _MockResponse(200, {"access_token": "short_ig_tok_123", "user_id": "17841400001"})

    async def get(self, url: str, params: dict | None = None, **kwargs):
        if url == instagram_oauth_service.INSTAGRAM_LONG_TOKEN_URL:
            return _MockResponse(
                200,
                {
                    "access_token": "long_ig_tok_secret_999",
                    "token_type": "bearer",
                    "expires_in": 5184000,
                },
            )
        if url == instagram_oauth_service.INSTAGRAM_ME_URL:
            return _MockResponse(
                200,
                {
                    "user_id": "17841400001",
                    "username": "acme_shop_ig",
                    "account_type": "BUSINESS",
                },
            )
        raise AssertionError(f"Unexpected URL: {url}")


def test_instagram_oauth_permissions_state_exchange_and_replay(monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "meta_login_config_id", "")
    monkeypatch.setattr(settings, "instagram_app_id", "ig_app_12345")
    monkeypatch.setattr(settings, "instagram_app_secret", "ig_secret_abcde")
    monkeypatch.setattr(
        settings,
        "instagram_oauth_redirect_uri",
        "https://example.ngrok.app/api/v1/integrations/instagram/oauth/callback",
    )
    monkeypatch.setattr(instagram_oauth_service.httpx, "AsyncClient", _MockAsyncClient)

    owner_client = TestClient(app)
    agent_client = TestClient(app)
    outsider_client = TestClient(app)

    _, org_id = _register_with_org(owner_client, "ig_owner", "IG OAuth Org")
    agent_email, _ = _register_with_org(agent_client, "ig_agent", "Agent Own Org")
    _register_with_org(outsider_client, "ig_out", "Outsider Org")

    # Add agent_client as 'agent' in org_id
    assert (
        owner_client.post(
            f"/api/v1/organizations/{org_id}/members",
            json={"email": agent_email, "role": "agent"},
        ).status_code
        == 201
    )

    # RBAC & tenant isolation: outsider and agent are forbidden (403)
    assert outsider_client.get(f"/api/v1/organizations/{org_id}/integrations/instagram/oauth/start").status_code == 403
    assert agent_client.get(f"/api/v1/organizations/{org_id}/integrations/instagram/oauth/start").status_code == 403

    # Owner starts OAuth
    start_res = owner_client.get(f"/api/v1/organizations/{org_id}/integrations/instagram/oauth/start")
    assert start_res.status_code == 200
    auth_url = start_res.json()["authorization_url"]
    parsed = urlparse(auth_url)
    assert parsed.netloc == "www.instagram.com"
    assert parsed.path == "/oauth/authorize"
    qs = parse_qs(parsed.query)
    assert qs["client_id"] == ["ig_app_12345"]
    assert qs["response_type"] == ["code"]
    assert "instagram_business_manage_messages" in qs["scope"][0]
    state_token = qs["state"][0]

    # Cancellation redirect
    cancel_res = owner_client.get(
        "/api/v1/integrations/instagram/oauth/callback",
        params={"error": "access_denied", "error_description": "User cancelled"},
        follow_redirects=False,
    )
    assert cancel_res.status_code == 302
    assert "instagram=cancelled" in cancel_res.headers["location"]

    # Invalid state rejected
    bad_state = owner_client.get(
        "/api/v1/integrations/instagram/oauth/callback",
        params={"code": "fake_code", "state": "nonexistent_state"},
        follow_redirects=False,
    )
    assert bad_state.status_code == 400

    # Valid callback exchanges code, encrypts token, saves username & account_id
    cb_res = owner_client.get(
        "/api/v1/integrations/instagram/oauth/callback",
        params={"code": "valid_auth_code", "state": state_token},
        follow_redirects=False,
    )
    assert cb_res.status_code == 302
    assert "instagram=connected" in cb_res.headers["location"]
    assert "username=acme_shop_ig" in cb_res.headers["location"]

    # Replay prevention: reusing the same state fails with 400
    replay_res = owner_client.get(
        "/api/v1/integrations/instagram/oauth/callback",
        params={"code": "valid_auth_code", "state": state_token},
        follow_redirects=False,
    )
    assert replay_res.status_code == 400

    # Verify encrypted storage in DB & that API never leaks raw token
    db = SessionLocal()
    try:
        cred = db.scalar(
            select(ChannelCredential).where(
                ChannelCredential.organization_id == uuid.UUID(org_id),
                ChannelCredential.platform == "instagram",
            )
        )
        assert cred is not None
        assert cred.instagram_account_id == "17841400001"
        assert cred.instagram_username == "acme_shop_ig"
        assert cred.token_expires_at is not None
        assert cred.encrypted_access_token != "long_ig_tok_secret_999"
        assert decrypt_secret(cred.encrypted_access_token or "") == "long_ig_tok_secret_999"
    finally:
        db.close()

    list_res = owner_client.get(f"/api/v1/organizations/{org_id}/integrations")
    assert list_res.status_code == 200
    assert "long_ig_tok_secret_999" not in list_res.text
    ig_item = next(i for i in list_res.json() if i["platform"] == "instagram")
    assert ig_item["instagram_username"] == "acme_shop_ig"
    assert ig_item["has_access_token"] is True

    # Expired state rejected
    start2 = owner_client.get(f"/api/v1/organizations/{org_id}/integrations/instagram/oauth/start")
    expired_state = parse_qs(urlparse(start2.json()["authorization_url"]).query)["state"][0]
    db = SessionLocal()
    try:
        st_row = db.scalar(select(OAuthState).where(OAuthState.state_token == expired_state))
        assert st_row is not None
        st_row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()
    finally:
        db.close()

    exp_res = owner_client.get(
        "/api/v1/integrations/instagram/oauth/callback",
        params={"code": "valid_code", "state": expired_state},
        follow_redirects=False,
    )
    assert exp_res.status_code == 400


class _MockUnifiedAsyncClient:
    def __init__(self, *args, **kwargs) -> None:
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def get(self, url: str, params: dict | None = None, **kwargs):
        if url == instagram_oauth_service.FACEBOOK_TOKEN_EXCHANGE_URL:
            assert params is not None
            assert params["client_id"] == "meta_app_999"
            assert params["code"] == "unified_auth_code"
            return _MockResponse(
                200,
                {
                    "access_token": "suat_secret_token_xyz",
                    "token_type": "bearer",
                },
            )
        if url == instagram_oauth_service.FACEBOOK_DEBUG_TOKEN_URL:
            return _MockResponse(
                200,
                {
                    "data": {
                        "type": "SYSTEM_USER",
                        "is_valid": True,
                        "expires_at": 0,
                    }
                },
            )
        if url == instagram_oauth_service.FACEBOOK_BUSINESSES_URL:
            return _MockResponse(
                200,
                {
                    "data": [
                        {
                            "id": "biz_1001",
                            "name": "Acme Business Portfolio",
                            "owned_instagram_accounts": {
                                "data": [
                                    {
                                        "id": "17841499999",
                                        "username": "acme_unified_ig",
                                    }
                                ]
                            },
                        }
                    ]
                },
            )
        raise AssertionError(f"Unexpected URL: {url}")


def test_instagram_unified_login_oauth_flow(monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "meta_app_id", "meta_app_999")
    monkeypatch.setattr(settings, "meta_app_secret", "meta_secret_999")
    monkeypatch.setattr(settings, "meta_login_config_id", "cfg_unified_777")
    monkeypatch.setattr(
        settings,
        "instagram_oauth_redirect_uri",
        "https://example.ngrok.app/api/v1/integrations/instagram/oauth/callback",
    )
    monkeypatch.setattr(instagram_oauth_service.httpx, "AsyncClient", _MockUnifiedAsyncClient)

    owner_client = TestClient(app)
    _, org_id = _register_with_org(owner_client, "uni_owner", "Unified Org")

    start_res = owner_client.get(f"/api/v1/organizations/{org_id}/integrations/instagram/oauth/start")
    assert start_res.status_code == 200
    auth_url = start_res.json()["authorization_url"]
    parsed = urlparse(auth_url)
    assert parsed.netloc == "www.facebook.com"
    assert parsed.path == "/dialog/oauth"
    qs = parse_qs(parsed.query)
    assert qs["client_id"] == ["meta_app_999"]
    assert qs["config_id"] == ["cfg_unified_777"]
    assert qs["response_type"] == ["code"]
    state_token = qs["state"][0]

    cb_res = owner_client.get(
        "/api/v1/integrations/instagram/oauth/callback",
        params={"code": "unified_auth_code", "state": state_token},
        follow_redirects=False,
    )
    assert cb_res.status_code == 302
    assert "instagram=connected" in cb_res.headers["location"]
    assert "username=acme_unified_ig" in cb_res.headers["location"]

    # Replay rejected
    assert (
        owner_client.get(
            "/api/v1/integrations/instagram/oauth/callback",
            params={"code": "unified_auth_code", "state": state_token},
            follow_redirects=False,
        ).status_code
        == 400
    )

    # Verify encrypted SUAT stored in channel_credentials and never exposed
    db = SessionLocal()
    try:
        cred = db.scalar(
            select(ChannelCredential).where(
                ChannelCredential.organization_id == uuid.UUID(org_id),
                ChannelCredential.platform == "instagram",
            )
        )
        assert cred is not None
        assert cred.instagram_account_id == "17841499999"
        assert cred.instagram_username == "acme_unified_ig"
        assert cred.token_expires_at is None  # Non-expiring SUAT
        assert decrypt_secret(cred.encrypted_access_token or "") == "suat_secret_token_xyz"
    finally:
        db.close()

    list_res = owner_client.get(f"/api/v1/organizations/{org_id}/integrations")
    assert list_res.status_code == 200
    assert "suat_secret_token_xyz" not in list_res.text
