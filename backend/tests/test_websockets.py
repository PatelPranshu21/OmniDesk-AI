import uuid

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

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


def test_websocket_rejects_unauthenticated_and_cross_tenant() -> None:
    anon_client = TestClient(app)
    client_a = TestClient(app)
    client_b = TestClient(app)

    org_a = _register_with_org(client_a, "ws_a", "WS Org A")
    _register_with_org(client_b, "ws_b", "WS Org B")

    # Unauthenticated rejected
    with pytest.raises(WebSocketDisconnect) as exc_anon:
        with anon_client.websocket_connect(f"/api/v1/ws/organizations/{org_a}"):
            pass
    assert exc_anon.value.code == 1008

    # Cross-tenant user B rejected from Org A WebSocket
    with pytest.raises(WebSocketDisconnect) as exc_cross:
        with client_b.websocket_connect(f"/api/v1/ws/organizations/{org_a}"):
            pass
    assert exc_cross.value.code == 1008


def test_websocket_live_events_and_delivery_status() -> None:
    client = TestClient(app)
    org_id = _register_with_org(client, "ws_live", "WS Live Org")

    with client.websocket_connect(f"/api/v1/ws/organizations/{org_id}") as ws:
        hello = ws.receive_json()
        assert hello["type"] == "connection.established"
        assert hello["organization_id"] == org_id

        # Ping/pong keepalive
        ws.send_text("ping")
        assert ws.receive_json() == {"type": "pong"}

        # Simulate inbound WhatsApp message -> triggers live message.created
        inbound = client.post(
            f"/api/v1/organizations/{org_id}/mock/inbound",
            json={
                "platform": "whatsapp",
                "customer_name": "Live Tester",
                "platform_user_id": "wa_live_001",
                "content": "Hello in real time!",
            },
        )
        assert inbound.status_code == 201
        conv_id = inbound.json()["conversation_id"]

        ev_in = ws.receive_json()
        assert ev_in["type"] == "message.created"
        assert ev_in["conversation_id"] == conv_id
        assert ev_in["message"]["content"] == "Hello in real time!"

        # Outbound reply -> triggers live message.created (sent)
        outbound = client.post(
            f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages",
            json={"content": "Replying live!"},
        )
        assert outbound.status_code == 201
        out_msg_id = outbound.json()["id"]
        assert outbound.json()["status"] == "sent"

        ev_out = ws.receive_json()
        assert ev_out["type"] == "message.created"
        assert ev_out["message"]["id"] == out_msg_id

        # Delivery status updates: sent -> delivered -> read via WebSocket + PostgreSQL
        for next_status in ("delivered", "read"):
            st_res = client.patch(
                f"/api/v1/organizations/{org_id}/messages/{out_msg_id}/status",
                json={"status": next_status},
            )
            assert st_res.status_code == 200
            ev_st = ws.receive_json()
            assert ev_st["type"] == "message.status_updated"
            assert ev_st["message_id"] == out_msg_id
            assert ev_st["status"] == next_status

        # Verify persisted status in PostgreSQL
        detail = client.get(f"/api/v1/organizations/{org_id}/conversations/{conv_id}").json()
        persisted_out = next(m for m in detail["messages"] if m["id"] == out_msg_id)
        assert persisted_out["status"] == "read"

        # Conversation status update -> triggers live conversation.updated
        conv_st = client.patch(
            f"/api/v1/organizations/{org_id}/conversations/{conv_id}/status",
            json={"status": "resolved"},
        )
        assert conv_st.status_code == 200
        ev_conv = ws.receive_json()
        assert ev_conv["type"] == "conversation.updated"
        assert ev_conv["status"] == "resolved"
