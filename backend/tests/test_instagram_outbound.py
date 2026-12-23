import uuid
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.integrations.instagram import adapter as ig_adapter_module
from app.main import app
from app.services import instagram_oauth_service


def _register_with_org(client: TestClient, prefix: str, org_name: str) -> str:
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
    return res.json()["organizations"][0]["id"]


class _MockHttpResp:
    def __init__(self, status_code: int, payload: dict) -> None:
        self.status_code = status_code
        self._payload = payload

    def json(self) -> dict:
        return self._payload


def test_real_instagram_outbound_success_failure_missing_creds_and_isolation(monkeypatch) -> None:
    client_a = TestClient(app)
    client_b = TestClient(app)

    org_a = _register_with_org(client_a, "ig_out_a", "IG Outbound Org A")
    org_b = _register_with_org(client_b, "ig_out_b", "IG Outbound Org B")

    # Create an Instagram conversation in Org A and Org B
    in_a = client_a.post(
        f"/api/v1/organizations/{org_a}/mock/inbound",
        json={
            "platform": "instagram",
            "customer_name": "Elena IG",
            "platform_user_id": "ig_recipient_101",
            "content": "Hi there!",
        },
    )
    assert in_a.status_code == 201
    conv_a = in_a.json()["conversation_id"]

    in_b = client_b.post(
        f"/api/v1/organizations/{org_b}/mock/inbound",
        json={
            "platform": "instagram",
            "customer_name": "Marco IG",
            "platform_user_id": "ig_recipient_202",
            "content": "Hello!",
        },
    )
    assert in_b.status_code == 201
    conv_b = in_b.json()["conversation_id"]

    # Switch to real mode for this test
    settings = get_settings()
    monkeypatch.setattr(settings, "integration_mode", "real")

    # 1. Missing credentials -> 400
    missing_res = client_a.post(
        f"/api/v1/organizations/{org_a}/conversations/{conv_a}/messages",
        json={"content": "Should fail without creds"},
    )
    assert missing_res.status_code == 400

    # Save encrypted Instagram credentials for Org A ONLY
    secret_tok = "real_ig_secret_token_do_not_leak"
    assert (
        client_a.put(
            f"/api/v1/organizations/{org_a}/integrations/instagram",
            json={
                "instagram_account_id": "17841455555",
                "access_token": secret_tok,
            },
        ).status_code
        == 200
    )

    # 2. Successful mocked Meta Graph API outbound dispatch
    captured: dict = {}

    class _SuccessClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def post(self, url: str, headers: dict, json: dict, **kwargs):
            captured["url"] = url
            captured["auth"] = headers.get("Authorization")
            captured["body"] = json
            return _MockHttpResp(200, {"message_id": "ig.real.mid.777"})

    monkeypatch.setattr(ig_adapter_module.httpx, "AsyncClient", _SuccessClient)

    ok_res = client_a.post(
        f"/api/v1/organizations/{org_a}/conversations/{conv_a}/messages",
        json={"content": "Hello from OmniDesk Real Mode!"},
    )
    assert ok_res.status_code == 201
    assert secret_tok not in ok_res.text
    data = ok_res.json()
    assert data["is_mock"] is False
    assert data["status"] == "sent"
    assert data["platform_message_id"] == "ig.real.mid.777"
    assert captured["url"] == "https://graph.facebook.com/v27.0/17841455555/messages"
    assert captured["auth"] == f"Bearer {secret_tok}"
    assert captured["body"]["recipient"]["id"] == "ig_recipient_101"

    # 3. Cross-organization isolation: Org B has no credentials -> 400 (cannot use Org A's)
    iso_own = client_b.post(
        f"/api/v1/organizations/{org_b}/conversations/{conv_b}/messages",
        json={"content": "Org B has no creds"},
    )
    assert iso_own.status_code == 400
    assert (
        client_b.post(
            f"/api/v1/organizations/{org_a}/conversations/{conv_a}/messages",
            json={"content": "Cross-tenant attempt"},
        ).status_code
        == 403
    )

    # 4. Failed Meta API response -> persisted with status='failed', no crash, no token leak
    class _FailClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def post(self, url: str, headers: dict, json: dict, **kwargs):
            return _MockHttpResp(400, {"error": {"message": "Invalid OAuth token"}})

    monkeypatch.setattr(ig_adapter_module.httpx, "AsyncClient", _FailClient)

    fail_res = client_a.post(
        f"/api/v1/organizations/{org_a}/conversations/{conv_a}/messages",
        json={"content": "This delivery fails"},
    )
    assert fail_res.status_code == 201
    assert secret_tok not in fail_res.text
    assert fail_res.json()["status"] == "failed"
    assert fail_res.json()["is_mock"] is False


def test_oauth_callback_rejects_empty_instagram_account_id(monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "meta_app_id", "meta_app_empty")
    monkeypatch.setattr(settings, "meta_app_secret", "meta_secret_empty")
    monkeypatch.setattr(settings, "meta_login_config_id", "cfg_empty")
    monkeypatch.setattr(
        settings,
        "instagram_oauth_redirect_uri",
        "https://example.ngrok.app/api/v1/integrations/instagram/oauth/callback",
    )

    class _EmptyAssetClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def get(self, url: str, params: dict | None = None, **kwargs):
            if url == instagram_oauth_service.FACEBOOK_TOKEN_EXCHANGE_URL:
                return _MockHttpResp(200, {"access_token": "tok_no_asset"})
            return _MockHttpResp(200, {"data": []})

    monkeypatch.setattr(instagram_oauth_service.httpx, "AsyncClient", _EmptyAssetClient)

    client = TestClient(app)
    org_id = _register_with_org(client, "empty_ig", "Empty IG Org")
    start = client.get(f"/api/v1/organizations/{org_id}/integrations/instagram/oauth/start")
    state = parse_qs(urlparse(start.json()["authorization_url"]).query)["state"][0]

    cb = client.get(
        "/api/v1/integrations/instagram/oauth/callback",
        params={"code": "some_code", "state": state},
        follow_redirects=False,
    )
    assert cb.status_code == 400
    assert "Instagram Professional Account ID" in cb.json()["detail"]
