import hashlib
import hmac
import json
import uuid

from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.secrets import decrypt_secret, encrypt_secret
from app.main import app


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


def test_secret_encryption_roundtrip() -> None:
    raw = "EAABsbCS1iHgBA_test_token_12345"
    enc = encrypt_secret(raw)
    assert enc != raw
    assert raw not in enc
    assert decrypt_secret(enc) == raw


def test_integrations_config_security_and_isolation() -> None:
    client_a = TestClient(app)
    client_b = TestClient(app)

    org_a = _register_with_org(client_a, "int_a", "Int Org A")
    _register_with_org(client_b, "int_b", "Int Org B")

    # Initial status is Mock Mode
    listed = client_a.get(f"/api/v1/organizations/{org_a}/integrations")
    assert listed.status_code == 200
    items = {i["platform"]: i for i in listed.json()}
    assert items["whatsapp"]["mode"] in ("mock", "real")
    assert items["whatsapp"]["has_access_token"] is False
    assert items["instagram"]["mode"] in ("mock", "real")

    # Tenant isolation: Org B cannot access Org A's integrations
    assert client_b.get(f"/api/v1/organizations/{org_a}/integrations").status_code == 403

    # Save WhatsApp credentials; ensure raw secret is NEVER returned
    secret_token = "super_secret_wa_token_xyz"
    app_secret = "meta_app_secret_987"
    updated = client_a.put(
        f"/api/v1/organizations/{org_a}/integrations/whatsapp",
        json={
            "meta_app_id": "1234567890",
            "business_account_id": "waba_111",
            "phone_number_id": "phone_222",
            "access_token": secret_token,
            "app_secret": app_secret,
            "webhook_verify_token": "verify_tok_abc",
        },
    )
    assert updated.status_code == 200
    body_text = updated.text
    assert secret_token not in body_text
    assert app_secret not in body_text
    assert updated.json()["has_access_token"] is True
    assert updated.json()["has_app_secret"] is True

    # Disconnect wipes credentials
    disc = client_a.post(f"/api/v1/organizations/{org_a}/integrations/whatsapp/disconnect")
    assert disc.status_code == 200
    assert disc.json()["has_access_token"] is False
    assert disc.json()["has_app_secret"] is False


def test_whatsapp_and_instagram_webhooks_signature_and_deduplication(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "meta_app_secret", "")
    client = TestClient(app)
    org_id = _register_with_org(client, "wh_org", "Webhook Org")

    app_secret = "test_hmac_secret_key"
    assert (
        client.put(
            f"/api/v1/organizations/{org_id}/integrations/whatsapp",
            json={"app_secret": app_secret},
        ).status_code
        == 200
    )

    wa_payload = {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "waba_001",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "contacts": [{"wa_id": "15551234567", "profile": {"name": "Nadia Kim"}}],
                            "messages": [
                                {
                                    "id": f"wamid.{uuid.uuid4().hex[:10]}",
                                    "from": "15551234567",
                                    "type": "text",
                                    "text": {"body": "Hello via Meta webhook!"},
                                }
                            ],
                        },
                    }
                ],
            }
        ],
    }
    raw_bytes = json.dumps(wa_payload).encode("utf-8")

    # Invalid signature rejected
    bad_sig = client.post(
        f"/api/v1/webhooks/whatsapp/{org_id}",
        content=raw_bytes,
        headers={"Content-Type": "application/json", "X-Hub-Signature-256": "sha256=invalid"},
    )
    assert bad_sig.status_code == 403

    # Valid signature accepted and processed
    valid_sig = "sha256=" + hmac.new(app_secret.encode("utf-8"), raw_bytes, hashlib.sha256).hexdigest()
    ok_res = client.post(
        f"/api/v1/webhooks/whatsapp/{org_id}",
        content=raw_bytes,
        headers={"Content-Type": "application/json", "X-Hub-Signature-256": valid_sig},
    )
    assert ok_res.status_code == 200
    assert ok_res.json()["processed"] == 1

    # Duplicate webhook delivery is deduplicated cleanly
    dup_res = client.post(
        f"/api/v1/webhooks/whatsapp/{org_id}",
        content=raw_bytes,
        headers={"Content-Type": "application/json", "X-Hub-Signature-256": valid_sig},
    )
    assert dup_res.status_code == 200
    assert dup_res.json()["processed"] == 0

    # Instagram webhook normalization & deduplication
    ig_payload = {
        "object": "instagram",
        "entry": [
            {
                "id": "ig_page_1",
                "messaging": [
                    {
                        "sender": {"id": "ig_sender_999"},
                        "message": {
                            "mid": f"igmid.{uuid.uuid4().hex[:10]}",
                            "text": "Hi from Instagram webhook!",
                        },
                    }
                ],
            }
        ],
    }
    ig_res = client.post(f"/api/v1/webhooks/instagram/{org_id}", json=ig_payload)
    assert ig_res.status_code == 200
    assert ig_res.json()["processed"] == 1

    ig_dup = client.post(f"/api/v1/webhooks/instagram/{org_id}", json=ig_payload)
    assert ig_dup.status_code == 200
    assert ig_dup.json()["processed"] == 0


def test_org_specific_webhook_verification_and_isolation() -> None:
    client_a = TestClient(app)
    client_b = TestClient(app)

    org_a = _register_with_org(client_a, "wh_ver_a", "WH Verify Org A")
    org_b = _register_with_org(client_b, "wh_ver_b", "WH Verify Org B")

    assert (
        client_a.put(
            f"/api/v1/organizations/{org_a}/integrations/instagram",
            json={"webhook_verify_token": "org_a_verify_secret_111"},
        ).status_code
        == 200
    )
    assert (
        client_b.put(
            f"/api/v1/organizations/{org_b}/integrations/instagram",
            json={"webhook_verify_token": "org_b_verify_secret_222"},
        ).status_code
        == 200
    )

    # Missing parameters / invalid mode -> 400
    assert (
        client_a.get(
            f"/api/v1/webhooks/instagram/{org_a}",
            params={"hub.mode": "unsubscribe", "hub.verify_token": "org_a_verify_secret_111", "hub.challenge": "12345"},
        ).status_code
        == 400
    )
    assert (
        client_a.get(
            f"/api/v1/webhooks/instagram/{org_a}",
            params={"hub.mode": "subscribe", "hub.verify_token": "org_a_verify_secret_111"},
        ).status_code
        == 400
    )

    # Invalid token -> 403
    assert (
        client_a.get(
            f"/api/v1/webhooks/instagram/{org_a}",
            params={"hub.mode": "subscribe", "hub.verify_token": "wrong_token", "hub.challenge": "99999"},
        ).status_code
        == 403
    )

    # Cross-org isolation: Org A's token rejected on Org B's webhook URL -> 403
    assert (
        client_a.get(
            f"/api/v1/webhooks/instagram/{org_b}",
            params={"hub.mode": "subscribe", "hub.verify_token": "org_a_verify_secret_111", "hub.challenge": "99999"},
        ).status_code
        == 403
    )

    # Valid Org A token -> 200 with exact hub.challenge plain text
    ok_res = client_a.get(
        f"/api/v1/webhooks/instagram/{org_a}",
        params={"hub.mode": "subscribe", "hub.verify_token": "org_a_verify_secret_111", "hub.challenge": "challenge_7890"},
    )
    assert ok_res.status_code == 200
    assert ok_res.text == "challenge_7890"


def test_instagram_changes_test_payload_and_empty_event_recording(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "meta_app_secret", "")
    client = TestClient(app)
    org_id = _register_with_org(client, "ig_chg", "IG Changes Org")

    # 1. Meta Developer Dashboard Test payload format: entry[].changes[] (field == "messages")
    mid = f"aWdfZAG1faXRlbToxOklHTWVzc2FnZAUlEOg_{uuid.uuid4().hex[:8]}"
    test_payload = {
        "object": "instagram",
        "entry": [
            {
                "id": "0",
                "time": 1700000000,
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "sender": {"id": "12334"},
                            "recipient": {"id": "23245"},
                            "timestamp": "1527459824",
                            "message": {"mid": mid, "text": "Meta Dashboard Test DM"},
                        },
                    }
                ],
            }
        ],
    }

    res = client.post(f"/api/v1/webhooks/instagram/{org_id}", json=test_payload)
    assert res.status_code == 200
    assert res.json()["processed"] == 1

    # Duplicate Meta test payload is deduplicated cleanly
    dup = client.post(f"/api/v1/webhooks/instagram/{org_id}", json=test_payload)
    assert dup.status_code == 200
    assert dup.json()["processed"] == 0

    # Verify last_webhook_at is now populated in integrations list
    integrations = client.get(f"/api/v1/organizations/{org_id}/integrations").json()
    ig_int = next(i for i in integrations if i["platform"] == "instagram")
    assert ig_int["last_webhook_at"] is not None

    # 2. Empty / malformed payload handled safely without 500
    empty_res = client.post(
        f"/api/v1/webhooks/instagram/{org_id}",
        json={"object": "instagram", "entry": ["not_a_dict", {"id": "1", "changes": ["bad"]}]},
    )
    assert empty_res.status_code == 200
    assert empty_res.json()["processed"] == 0
