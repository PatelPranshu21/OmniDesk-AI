import asyncio
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.integrations.instagram import adapter as ig_adapter_module
from app.main import app
from app.models.customer import Customer, CustomerIdentity
from app.services import integration_service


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


class _MockResp:
    def __init__(self, status_code: int, payload: dict) -> None:
        self.status_code = status_code
        self._payload = payload

    def json(self) -> dict:
        return self._payload


def test_instagram_profile_enrichment_and_fallback(monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "integration_mode", "real")
    monkeypatch.setattr(settings, "meta_app_secret", "")

    client = TestClient(app)
    org_id = _register_with_org(client, "ig_prof", "IG Profile Org")

    assert (
        client.put(
            f"/api/v1/organizations/{org_id}/integrations/instagram",
            json={
                "instagram_account_id": "17841400099",
                "access_token": "tok_profile_test",
            },
        ).status_code
        == 200
    )

    igsid = f"igsid_{uuid.uuid4().hex[:8]}"
    # Create fallback customer via inbound webhook
    assert (
        client.post(
            f"/api/v1/organizations/{org_id}/mock/inbound",
            json={
                "platform": "instagram",
                "customer_name": f"Instagram User {igsid[-4:]}",
                "platform_user_id": igsid,
                "content": "Hi from real IG!",
            },
        ).status_code
        == 201
    )

    # Mock Graph API v27.0 profile response with a realistic >512-char Instagram CDN URL
    long_avatar_url = "https://scontent.cdninstagram.com/v/t51.2885-19/profile_pic.jpg?" + ("a=1234567890&" * 50)
    assert len(long_avatar_url) > 600

    class _ProfileClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def get(self, url: str, headers: dict, params: dict, **kwargs):
            assert url == f"https://graph.facebook.com/v27.0/{igsid}"
            assert params["fields"] == "name,username,profile_pic"
            return _MockResp(
                200,
                {
                    "name": "Aarav Mehta",
                    "username": "aarav.mehta",
                    "profile_pic": long_avatar_url,
                },
            )

    monkeypatch.setattr(ig_adapter_module.httpx, "AsyncClient", _ProfileClient)
    asyncio.run(integration_service.enrich_instagram_customer_profile(uuid.UUID(org_id), igsid))

    db = SessionLocal()
    try:
        ident = db.scalar(
            select(CustomerIdentity).where(
                CustomerIdentity.organization_id == uuid.UUID(org_id),
                CustomerIdentity.platform_user_id == igsid,
            )
        )
        assert ident is not None
        assert ident.platform_username == "@aarav.mehta"
        cust = db.get(Customer, ident.customer_id)
        assert cust is not None
        assert cust.display_name == "Aarav Mehta"
        assert cust.avatar_url == long_avatar_url
    finally:
        db.close()

    # Verify inbox API returns the enriched display_name, handle, and long avatar_url
    convs = client.get(f"/api/v1/organizations/{org_id}/conversations").json()["items"]
    assert convs[0]["customer_name"] == "Aarav Mehta"
    assert convs[0]["customer_handle"] == "@aarav.mehta"
    assert convs[0]["customer_avatar_url"] == long_avatar_url

    # Fallback on API failure does not raise
    class _FailProfileClient(_ProfileClient):
        async def get(self, url: str, headers: dict, params: dict, **kwargs):
            return _MockResp(403, {"error": {"message": "Permission denied"}})

    monkeypatch.setattr(ig_adapter_module.httpx, "AsyncClient", _FailProfileClient)
    asyncio.run(integration_service.enrich_instagram_customer_profile(uuid.UUID(org_id), "nonexistent_igsid"))


def test_instagram_messaging_seen_webhook_and_deduplication(monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "integration_mode", "real")
    monkeypatch.setattr(settings, "meta_app_secret", "")

    client = TestClient(app)
    org_id = _register_with_org(client, "ig_seen", "IG Seen Org")

    assert (
        client.put(
            f"/api/v1/organizations/{org_id}/integrations/instagram",
            json={"instagram_account_id": "17841400088", "access_token": "tok_seen_test"},
        ).status_code
        == 200
    )

    in_res = client.post(
        f"/api/v1/organizations/{org_id}/mock/inbound",
        json={
            "platform": "instagram",
            "customer_name": "Riya",
            "platform_user_id": "ig_riya_01",
            "content": "Is this available?",
        },
    )
    conv_id = in_res.json()["conversation_id"]

    mid = f"ig.mid.seen.{uuid.uuid4().hex[:10]}"

    class _SendClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def post(self, url: str, headers: dict, json: dict, **kwargs):
            return _MockResp(200, {"message_id": mid})

    monkeypatch.setattr(ig_adapter_module.httpx, "AsyncClient", _SendClient)

    out_res = client.post(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages",
        json={"content": "Yes, in stock!"},
    )
    assert out_res.status_code == 201
    msg_id = out_res.json()["id"]
    # Real mode stays strictly at 'sent' (1 grey tick) until Meta sends messaging_seen
    assert out_res.json()["status"] == "sent"

    # Send Meta messaging_seen webhook
    seen_payload = {
        "object": "instagram",
        "entry": [
            {
                "id": "17841400088",
                "time": 1700000100,
                "messaging": [
                    {
                        "sender": {"id": "ig_riya_01"},
                        "recipient": {"id": "17841400088"},
                        "timestamp": 1700000100,
                        "read": {"mid": mid},
                    }
                ],
            }
        ],
    }
    wh1 = client.post(f"/api/v1/webhooks/instagram/{org_id}", json=seen_payload)
    assert wh1.status_code == 200
    assert wh1.json()["processed"] == 1

    # Duplicate messaging_seen is idempotent
    wh2 = client.post(f"/api/v1/webhooks/instagram/{org_id}", json=seen_payload)
    assert wh2.status_code == 200
    assert wh2.json()["processed"] == 0

    # Verify status persisted as 'read' in PostgreSQL
    detail = client.get(f"/api/v1/organizations/{org_id}/conversations/{conv_id}").json()
    out_msg = next(m for m in detail["messages"] if m["id"] == msg_id)
    assert out_msg["status"] == "read"


def test_instagram_profile_missing_fields_and_exception_handling(monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "integration_mode", "real")

    client = TestClient(app)
    org_id = _register_with_org(client, "ig_prof_miss", "IG Prof Miss Org")
    assert (
        client.put(
            f"/api/v1/organizations/{org_id}/integrations/instagram",
            json={"instagram_account_id": "17841400077", "access_token": "tok_miss"},
        ).status_code
        == 200
    )

    igsid = f"igsid_{uuid.uuid4().hex[:8]}"
    assert (
        client.post(
            f"/api/v1/organizations/{org_id}/mock/inbound",
            json={
                "platform": "instagram",
                "customer_name": f"Instagram User {igsid[-4:]}",
                "platform_user_id": igsid,
                "content": "Hello",
            },
        ).status_code
        == 201
    )

    # 1. Meta HTTP 200 with missing profile fields (only id) -> preserves fallback safely
    class _EmptyFieldsClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def get(self, url: str, headers: dict, params: dict, **kwargs):
            return _MockResp(200, {"id": igsid})

    monkeypatch.setattr(ig_adapter_module.httpx, "AsyncClient", _EmptyFieldsClient)
    asyncio.run(integration_service.enrich_instagram_customer_profile(uuid.UUID(org_id), igsid))

    db = SessionLocal()
    try:
        ident = db.scalar(
            select(CustomerIdentity).where(
                CustomerIdentity.organization_id == uuid.UUID(org_id),
                CustomerIdentity.platform_user_id == igsid,
            )
        )
        assert ident is not None
        cust = db.get(Customer, ident.customer_id)
        assert cust is not None
        assert cust.display_name == f"Instagram User {igsid[-4:]}"
    finally:
        db.close()

    # 2. Profile API network exception -> handled gracefully without raising
    class _RaisingClient(_EmptyFieldsClient):
        async def get(self, url: str, headers: dict, params: dict, **kwargs):
            raise RuntimeError("Simulated network timeout")

    monkeypatch.setattr(ig_adapter_module.httpx, "AsyncClient", _RaisingClient)
    asyncio.run(integration_service.enrich_instagram_customer_profile(uuid.UUID(org_id), igsid))


def test_instagram_messaging_seen_watermark_and_tenant_isolation(monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "integration_mode", "real")
    monkeypatch.setattr(settings, "meta_app_secret", "")

    client_a = TestClient(app)
    client_b = TestClient(app)
    org_a = _register_with_org(client_a, "wm_a", "WM Org A")
    org_b = _register_with_org(client_b, "wm_b", "WM Org B")

    for cli, oid, acc in ((client_a, org_a, "17841400111"), (client_b, org_b, "17841400222")):
        assert (
            cli.put(
                f"/api/v1/organizations/{oid}/integrations/instagram",
                json={"instagram_account_id": acc, "access_token": "tok_wm"},
            ).status_code
            == 200
        )

    sender_igsid = f"ig_wm_{uuid.uuid4().hex[:8]}"
    in_a = client_a.post(
        f"/api/v1/organizations/{org_a}/mock/inbound",
        json={
            "platform": "instagram",
            "customer_name": "Karan",
            "platform_user_id": sender_igsid,
            "content": "Hi Org A",
        },
    )
    conv_a = in_a.json()["conversation_id"]
    in_msg_a_id = in_a.json()["id"]

    in_b = client_b.post(
        f"/api/v1/organizations/{org_b}/mock/inbound",
        json={
            "platform": "instagram",
            "customer_name": "Karan",
            "platform_user_id": sender_igsid,
            "content": "Hi Org B",
        },
    )
    conv_b = in_b.json()["conversation_id"]

    class _SendClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def post(self, url: str, headers: dict, json: dict, **kwargs):
            return _MockResp(200, {"message_id": f"ig.wm.mid.{uuid.uuid4().hex[:8]}"})

    monkeypatch.setattr(ig_adapter_module.httpx, "AsyncClient", _SendClient)

    out_a = client_a.post(
        f"/api/v1/organizations/{org_a}/conversations/{conv_a}/messages",
        json={"content": "Reply from Org A"},
    )
    assert out_a.status_code == 201
    out_a_id = out_a.json()["id"]

    out_b = client_b.post(
        f"/api/v1/organizations/{org_b}/conversations/{conv_b}/messages",
        json={"content": "Reply from Org B"},
    )
    assert out_b.status_code == 201
    out_b_id = out_b.json()["id"]

    # Send watermark read receipt to Org A ONLY (future watermark in ms)
    watermark_ms = 2_000_000_000_000
    wm_payload = {
        "object": "instagram",
        "entry": [
            {
                "id": "17841400111",
                "time": 1700000200,
                "messaging": [
                    {
                        "sender": {"id": sender_igsid},
                        "recipient": {"id": "17841400111"},
                        "timestamp": 1700000200,
                        "read": {"watermark": watermark_ms},
                    }
                ],
            }
        ],
    }

    wh1 = client_a.post(f"/api/v1/webhooks/instagram/{org_a}", json=wm_payload)
    assert wh1.status_code == 200
    assert wh1.json()["processed"] == 1

    # Duplicate watermark event is idempotent
    wh2 = client_a.post(f"/api/v1/webhooks/instagram/{org_a}", json=wm_payload)
    assert wh2.status_code == 200
    assert wh2.json()["processed"] == 0

    # Org A outbound message is 'read', Org A inbound message is untouched ('received')
    detail_a = client_a.get(f"/api/v1/organizations/{org_a}/conversations/{conv_a}").json()
    msgs_a = {m["id"]: m["status"] for m in detail_a["messages"]}
    assert msgs_a[out_a_id] == "read"
    assert msgs_a[in_msg_a_id] == "received"

    # Org B outbound message remains 'sent' (strict tenant isolation)
    detail_b = client_b.get(f"/api/v1/organizations/{org_b}/conversations/{conv_b}").json()
    msgs_b = {m["id"]: m["status"] for m in detail_b["messages"]}
    assert msgs_b[out_b_id] == "sent"


def test_instagram_messaging_seen_prefix_mismatch_fallback_and_isolation(monkeypatch) -> None:
    """Verifies Send API (new_ig_dm_item) vs webhook read.mid (ig_dm_item) mismatch fallback."""
    from datetime import datetime, timedelta, timezone
    from app.models.message import Message

    settings = get_settings()
    monkeypatch.setattr(settings, "integration_mode", "real")
    monkeypatch.setattr(settings, "meta_app_secret", "")

    client = TestClient(app)
    org_id = _register_with_org(client, "ig_pre", "IG Prefix Org")

    assert (
        client.put(
            f"/api/v1/organizations/{org_id}/integrations/instagram",
            json={"instagram_account_id": "17841400333", "access_token": "tok_pre"},
        ).status_code
        == 200
    )

    cust1_igsid = f"ig_c1_{uuid.uuid4().hex[:8]}"
    cust2_igsid = f"ig_c2_{uuid.uuid4().hex[:8]}"

    conv1 = client.post(
        f"/api/v1/organizations/{org_id}/mock/inbound",
        json={"platform": "instagram", "customer_name": "Cust 1", "platform_user_id": cust1_igsid, "content": "Hi 1"},
    ).json()["conversation_id"]
    conv2 = client.post(
        f"/api/v1/organizations/{org_id}/mock/inbound",
        json={"platform": "instagram", "customer_name": "Cust 2", "platform_user_id": cust2_igsid, "content": "Hi 2"},
    ).json()["conversation_id"]

    class _PrefixSendClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def post(self, url: str, headers: dict, json: dict, **kwargs):
            return _MockResp(200, {"message_id": f"bmV3X2lnX2RtX2l0ZAW0_{uuid.uuid4().hex[:8]}"})

    monkeypatch.setattr(ig_adapter_module.httpx, "AsyncClient", _PrefixSendClient)

    m1_before = client.post(
        f"/api/v1/organizations/{org_id}/conversations/{conv1}/messages",
        json={"content": "Sent before read"},
    ).json()["id"]
    m1_after = client.post(
        f"/api/v1/organizations/{org_id}/conversations/{conv1}/messages",
        json={"content": "Sent after read"},
    ).json()["id"]
    m2_other_cust = client.post(
        f"/api/v1/organizations/{org_id}/conversations/{conv2}/messages",
        json={"content": "Other customer msg"},
    ).json()["id"]

    # Place m1_after 10 minutes in the future so read_ts falls strictly between m1_before and m1_after
    now = datetime.now(timezone.utc)
    db = SessionLocal()
    try:
        row_after = db.get(Message, uuid.UUID(m1_after))
        assert row_after is not None
        row_after.sent_at = now + timedelta(minutes=10)
        db.commit()
    finally:
        db.close()

    read_ts_ms = int((now + timedelta(minutes=1)).timestamp() * 1000)
    mismatch_payload = {
        "object": "instagram",
        "entry": [
            {
                "id": "17841400333",
                "time": read_ts_ms,
                "messaging": [
                    {
                        "sender": {"id": cust1_igsid},
                        "recipient": {"id": "17841400333"},
                        "timestamp": read_ts_ms,
                        "read": {"mid": f"aWdfZAG1faXRlbTox_{uuid.uuid4().hex[:8]}"},
                    }
                ],
            }
        ],
    }

    with client.websocket_connect(f"/api/v1/ws/organizations/{org_id}") as ws:
        assert ws.receive_json()["type"] == "connection.established"

        wh1 = client.post(f"/api/v1/webhooks/instagram/{org_id}", json=mismatch_payload)
        assert wh1.status_code == 200
        assert wh1.json()["processed"] == 1

        ws_ev = ws.receive_json()
        assert ws_ev["type"] == "message.status_updated"
        assert ws_ev["message_id"] == m1_before
        assert ws_ev["status"] == "read"

    # Duplicate webhook is idempotent
    wh2 = client.post(f"/api/v1/webhooks/instagram/{org_id}", json=mismatch_payload)
    assert wh2.status_code == 200
    assert wh2.json()["processed"] == 0

    # Verify: m1_before == read, m1_after == sent, m2_other_cust == sent
    d1 = {m["id"]: m["status"] for m in client.get(f"/api/v1/organizations/{org_id}/conversations/{conv1}").json()["messages"]}
    d2 = {m["id"]: m["status"] for m in client.get(f"/api/v1/organizations/{org_id}/conversations/{conv2}").json()["messages"]}
    assert d1[m1_before] == "read"
    assert d1[m1_after] == "sent"
    assert d2[m2_other_cust] == "sent"
