import uuid

from fastapi.testclient import TestClient

from app.main import app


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
    data = res.json()
    return data["user"]["id"], data["organizations"][0]["id"]


def test_inbox_inbound_outbound_status_tags_notes_and_filters() -> None:
    client = TestClient(app)
    user_id, org_id = _register_with_org(client, "inbox", "Inbox Test Org")

    # Simulate WhatsApp inbound
    wa_msg = client.post(
        f"/api/v1/organizations/{org_id}/mock/inbound",
        json={
            "platform": "whatsapp",
            "customer_name": "Jordan Lee",
            "platform_user_id": "wa_15550001111",
            "platform_username": "+1 555 000 1111",
            "phone": "+1 555 000 1111",
            "content": "Hi, I need help with my order.",
            "platform_message_id": "wamid.dup.test.1",
        },
    )
    assert wa_msg.status_code == 201
    wa_data = wa_msg.json()
    assert wa_data["direction"] == "inbound"
    assert wa_data["is_mock"] is True
    conv_id = wa_data["conversation_id"]

    # Duplicate platform_message_id should not create a duplicate message
    wa_dup = client.post(
        f"/api/v1/organizations/{org_id}/mock/inbound",
        json={
            "platform": "whatsapp",
            "customer_name": "Jordan Lee",
            "platform_user_id": "wa_15550001111",
            "content": "Hi, I need help with my order.",
            "platform_message_id": "wamid.dup.test.1",
        },
    )
    assert wa_dup.status_code == 201
    assert wa_dup.json()["id"] == wa_data["id"]

    # Simulate Instagram inbound with SAME display name — must NOT auto-merge customers
    ig_msg = client.post(
        f"/api/v1/organizations/{org_id}/mock/inbound",
        json={
            "platform": "instagram",
            "customer_name": "Jordan Lee",
            "platform_user_id": "ig_999888777",
            "platform_username": "@jordan.lee",
            "content": "Do you have size M in stock?",
        },
    )
    assert ig_msg.status_code == 201
    ig_conv_id = ig_msg.json()["conversation_id"]
    assert ig_conv_id != conv_id

    # Verify list & channel filters
    all_convs = client.get(f"/api/v1/organizations/{org_id}/conversations").json()
    assert all_convs["total"] == 2

    wa_only = client.get(f"/api/v1/organizations/{org_id}/conversations?platform=whatsapp").json()
    assert wa_only["total"] == 1
    assert wa_only["items"][0]["platform"] == "whatsapp"

    ig_only = client.get(f"/api/v1/organizations/{org_id}/conversations?platform=instagram").json()
    assert ig_only["total"] == 1
    assert ig_only["items"][0]["platform"] == "instagram"

    # Send outbound mock reply on WhatsApp conversation
    reply = client.post(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages",
        json={"content": "Sure! Could you share your order number?"},
    )
    assert reply.status_code == 201
    assert reply.json()["direction"] == "outbound"
    assert reply.json()["is_mock"] is True

    # Status transitions: open -> pending -> resolved
    assert (
        client.patch(
            f"/api/v1/organizations/{org_id}/conversations/{conv_id}/status",
            json={"status": "pending"},
        ).json()["status"]
        == "pending"
    )
    assert (
        client.patch(
            f"/api/v1/organizations/{org_id}/conversations/{conv_id}/status",
            json={"status": "resolved"},
        ).json()["status"]
        == "resolved"
    )

    # Filter by status=resolved
    resolved_list = client.get(f"/api/v1/organizations/{org_id}/conversations?status=resolved").json()
    assert resolved_list["total"] == 1
    assert resolved_list["items"][0]["id"] == conv_id

    # Add tag & internal note & assign
    tag_res = client.post(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/tags",
        json={"name": "VIP", "color": "#10b981"},
    )
    assert tag_res.status_code == 201
    tag_id = tag_res.json()["id"]

    note_res = client.post(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/notes",
        json={"content": "Internal note: check warehouse stock."},
    )
    assert note_res.status_code == 201

    assign_res = client.patch(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/assign",
        json={"assigned_user_id": user_id},
    )
    assert assign_res.status_code == 200
    assert assign_res.json()["assigned_user_id"] == user_id

    # Fetch full detail
    detail = client.get(f"/api/v1/organizations/{org_id}/conversations/{conv_id}").json()
    assert len(detail["messages"]) == 2
    assert len(detail["notes"]) == 1
    assert len(detail["conversation"]["tags"]) == 1
    assert detail["conversation"]["unread_count"] == 0

    # Remove tag
    assert (
        client.delete(
            f"/api/v1/organizations/{org_id}/conversations/{conv_id}/tags/{tag_id}"
        ).status_code
        == 204
    )


def test_inbox_strict_organization_isolation() -> None:
    client_a = TestClient(app)
    client_b = TestClient(app)

    _, org_a = _register_with_org(client_a, "tenant_a", "Tenant A")
    _, org_b = _register_with_org(client_b, "tenant_b", "Tenant B")

    seed = client_a.post(f"/api/v1/organizations/{org_a}/mock/seed")
    assert seed.status_code == 200
    assert seed.json()["seeded"] is True
    assert seed.json()["conversations_created"] == 5

    # Second seed call is idempotent
    seed2 = client_a.post(f"/api/v1/organizations/{org_a}/mock/seed")
    assert seed2.json()["seeded"] is False

    conv_a_id = client_a.get(f"/api/v1/organizations/{org_a}/conversations").json()["items"][0]["id"]

    # Tenant B cannot access Tenant A's inbox or conversations
    assert client_b.get(f"/api/v1/organizations/{org_a}/conversations").status_code == 403
    assert client_b.get(f"/api/v1/organizations/{org_a}/conversations/{conv_a_id}").status_code == 403
    assert (
        client_b.post(
            f"/api/v1/organizations/{org_a}/conversations/{conv_a_id}/messages",
            json={"content": "Unauthorized reply"},
        ).status_code
        == 403
    )

    # Tenant B's own inbox is empty
    assert client_b.get(f"/api/v1/organizations/{org_b}/conversations").json()["total"] == 0
