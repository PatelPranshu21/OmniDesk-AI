import uuid

from fastapi.testclient import TestClient

from app.core.config import get_settings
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


def test_instagram_reactions_edits_deletes_and_story_mentions(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "meta_app_secret", "")
    client = TestClient(app)
    org_id = _register_with_org(client, "ig_adv", "IG Advanced Org")

    sender_id = f"ig_adv_{uuid.uuid4().hex[:8]}"
    mid = f"igmid.adv.{uuid.uuid4().hex[:8]}"

    # 1. Receive initial inbound DM
    dm_payload = {
        "object": "instagram",
        "entry": [
            {
                "id": "17841400555",
                "messaging": [
                    {
                        "sender": {"id": sender_id},
                        "recipient": {"id": "17841400555"},
                        "timestamp": 1700001000,
                        "message": {"mid": mid, "text": "Original text"},
                    }
                ],
            }
        ],
    }
    assert client.post(f"/api/v1/webhooks/instagram/{org_id}", json=dm_payload).json()["processed"] == 1
    conv_id = client.get(f"/api/v1/organizations/{org_id}/conversations").json()["items"][0]["id"]

    with client.websocket_connect(f"/api/v1/ws/organizations/{org_id}") as ws:
        assert ws.receive_json()["type"] == "connection.established"

        # 2. Reaction: react ❤️
        react_payload = {
            "object": "instagram",
            "entry": [
                {
                    "id": "17841400555",
                    "messaging": [
                        {
                            "sender": {"id": sender_id},
                            "recipient": {"id": "17841400555"},
                            "timestamp": 1700001010,
                            "reaction": {
                                "mid": mid,
                                "action": "react",
                                "reaction": "love",
                                "emoji": "❤️",
                            },
                        }
                    ],
                }
            ],
        }
        assert client.post(f"/api/v1/webhooks/instagram/{org_id}", json=react_payload).json()["processed"] == 1
        assert ws.receive_json()["type"] == "message.reaction_updated"
        # Duplicate reaction deduplicated
        assert client.post(f"/api/v1/webhooks/instagram/{org_id}", json=react_payload).json()["processed"] == 0

        detail = client.get(f"/api/v1/organizations/{org_id}/conversations/{conv_id}").json()
        assert len(detail["messages"][0]["reactions"]) == 1
        assert detail["messages"][0]["reactions"][0]["emoji"] == "❤️"

        # 3. Reaction: unreact
        unreact_payload = {
            "object": "instagram",
            "entry": [
                {
                    "id": "17841400555",
                    "messaging": [
                        {
                            "sender": {"id": sender_id},
                            "recipient": {"id": "17841400555"},
                            "timestamp": 1700001020,
                            "reaction": {"mid": mid, "action": "unreact"},
                        }
                    ],
                }
            ],
        }
        assert client.post(f"/api/v1/webhooks/instagram/{org_id}", json=unreact_payload).json()["processed"] == 1
        assert ws.receive_json()["type"] == "message.reaction_updated"

        detail = client.get(f"/api/v1/organizations/{org_id}/conversations/{conv_id}").json()
        assert detail["messages"][0]["reactions"] == []

        # 4. Edit message (message_edit)
        edit_payload = {
            "object": "instagram",
            "entry": [
                {
                    "id": "17841400555",
                    "messaging": [
                        {
                            "sender": {"id": sender_id},
                            "recipient": {"id": "17841400555"},
                            "timestamp": 1700001030,
                            "message_edit": {"mid": mid, "text": "Edited text!", "num_edit": 1},
                        }
                    ],
                }
            ],
        }
        assert client.post(f"/api/v1/webhooks/instagram/{org_id}", json=edit_payload).json()["processed"] == 1
        assert ws.receive_json()["type"] == "message.edited"

        detail = client.get(f"/api/v1/organizations/{org_id}/conversations/{conv_id}").json()
        assert detail["messages"][0]["content"] == "Edited text!"
        assert detail["messages"][0]["is_edited"] is True

        # 5. Delete / Unsend message (message.is_deleted == True)
        del_payload = {
            "object": "instagram",
            "entry": [
                {
                    "id": "17841400555",
                    "messaging": [
                        {
                            "sender": {"id": sender_id},
                            "recipient": {"id": "17841400555"},
                            "timestamp": 1700001040,
                            "message": {"mid": mid, "is_deleted": True},
                        }
                    ],
                }
            ],
        }
        assert client.post(f"/api/v1/webhooks/instagram/{org_id}", json=del_payload).json()["processed"] == 1
        assert ws.receive_json()["type"] == "message.deleted"

        detail = client.get(f"/api/v1/organizations/{org_id}/conversations/{conv_id}").json()
        assert detail["messages"][0]["is_deleted"] is True
        assert detail["messages"][0]["content"] == "This message was unsent."

        # 6. Story Mention attachment
        story_mid = f"igmid.story.{uuid.uuid4().hex[:8]}"
        story_payload = {
            "object": "instagram",
            "entry": [
                {
                    "id": "17841400555",
                    "messaging": [
                        {
                            "sender": {"id": sender_id},
                            "recipient": {"id": "17841400555"},
                            "timestamp": 1700001050,
                            "message": {
                                "mid": story_mid,
                                "attachments": [
                                    {
                                        "type": "story_mention",
                                        "payload": {"url": "https://cdn.example.com/story_123.mp4"},
                                    }
                                ],
                            },
                        }
                    ],
                }
            ],
        }
        assert client.post(f"/api/v1/webhooks/instagram/{org_id}", json=story_payload).json()["processed"] == 1
        assert ws.receive_json()["type"] == "message.created"

        detail = client.get(f"/api/v1/organizations/{org_id}/conversations/{conv_id}").json()
        story_msg = next(m for m in detail["messages"] if m["platform_message_id"] == story_mid)
        assert story_msg["message_type"] == "story_mention"
        assert story_msg["story_mention_url"] == "https://cdn.example.com/story_123.mp4"


def test_canonical_ig_message_id_matcher_unit_and_e2e_reaction(monkeypatch) -> None:
    import base64
    from app.integrations.instagram.message_id import extract_canonical_ig_message_id
    from app.integrations.instagram import adapter as ig_adapter_module

    # 1. Unit tests for canonical ID extraction (both standard Base64 and Meta Z-escaped Base64)
    numeric_tuple = "17841476871347618:340282366841710301244259874753218678223:33167590140858459672290106626015232"
    other_tuple = "17841476871347618:340282366841710301244259874753218678223:99999999999999999999999999999999999"

    # Real Meta Z-escaped Base64 formats (ZA->Z, ZB->+, ZC->/, ZD->=)
    send_api_mid = "bmV3X2lnX2RtX2l0ZAW06MTpJR01lc3NhZA2VJRDoxNzg0MTQ3Njg3MTM0NzYxODozNDAyODIzNjY4NDE3MTAzMDEyNDQyNTk4NzQ3NTMyMTg2NzgyMjM6MzMxNjc1OTAxNDA4NTg0NTk2NzIyOTAxMDY2MjYwMTUyMzIZD"
    webhook_mid = "aWdfZAG1faXRlbToxOklHTWVzc2FnZAUlEOjE3ODQxNDc2ODcxMzQ3NjE4OjM0MDI4MjM2Njg0MTcxMDMwMTI0NDI1OTg3NDc1MzIxODY3ODIyMzozMzE2NzU5MDE0MDg1ODQ1OTY3MjI5MDEwNjYyNjAxNTIzMgZDZD"
    other_webhook_mid = base64.b64encode(f"ig_dm_item:1:IGMessageID:{other_tuple}".encode()).decode()

    assert extract_canonical_ig_message_id(send_api_mid) == numeric_tuple
    assert extract_canonical_ig_message_id(webhook_mid) == numeric_tuple
    assert extract_canonical_ig_message_id(send_api_mid) == extract_canonical_ig_message_id(webhook_mid)
    assert extract_canonical_ig_message_id(webhook_mid) != extract_canonical_ig_message_id(other_webhook_mid)

    # Invalid / malformed / non-Instagram IDs return None
    assert extract_canonical_ig_message_id("not-valid-base64!!!") is None
    assert extract_canonical_ig_message_id("wamid.HBgM1234567890") is None
    assert extract_canonical_ig_message_id(base64.b64encode(b"ig_dm_item:1:IGMessageID:123").decode()) is None
    assert extract_canonical_ig_message_id(None) is None

    # 2. End-to-end: outbound message stored with new_ig_dm_item receives reaction with ig_dm_item
    settings = get_settings()
    monkeypatch.setattr(settings, "integration_mode", "real")
    monkeypatch.setattr(settings, "meta_app_secret", "")

    client = TestClient(app)
    org_id = _register_with_org(client, "ig_can", "IG Canonical Org")
    assert (
        client.put(
            f"/api/v1/organizations/{org_id}/integrations/instagram",
            json={"instagram_account_id": "17841476871347618", "access_token": "tok_can"},
        ).status_code
        == 200
    )

    sender_id = f"ig_can_{uuid.uuid4().hex[:8]}"
    conv_id = client.post(
        f"/api/v1/organizations/{org_id}/mock/inbound",
        json={"platform": "instagram", "customer_name": "Canonical User", "platform_user_id": sender_id, "content": "Hi"},
    ).json()["conversation_id"]

    class _Resp:
        status_code = 200
        def json(self):
            return {"message_id": send_api_mid}

    class _SendClient:
        def __init__(self, *args, **kwargs):
            pass
        async def __aenter__(self):
            return self
        async def __aexit__(self, *args):
            return False
        async def post(self, *args, **kwargs):
            return _Resp()

    monkeypatch.setattr(ig_adapter_module.httpx, "AsyncClient", _SendClient)

    out_msg_id = client.post(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages",
        json={"content": "Outbound reply to react to"},
    ).json()["id"]

    # Customer reacts with angry (😡) using ig_dm_item mid
    react_payload = {
        "object": "instagram",
        "entry": [
            {
                "id": "17841476871347618",
                "messaging": [
                    {
                        "sender": {"id": sender_id},
                        "recipient": {"id": "17841476871347618"},
                        "timestamp": 1798019874900,
                        "reaction": {"mid": webhook_mid, "action": "react", "reaction": "angry"},
                    }
                ],
            }
        ],
    }
    res = client.post(f"/api/v1/webhooks/instagram/{org_id}", json=react_payload)
    assert res.status_code == 200
    assert res.json()["processed"] == 1

    detail = client.get(f"/api/v1/organizations/{org_id}/conversations/{conv_id}").json()
    target = next(m for m in detail["messages"] if m["id"] == out_msg_id)
    assert len(target["reactions"]) == 1
    assert target["reactions"][0]["emoji"] == "😡"


def test_instagram_reaction_activity_preview_closed_open_switch_and_unreact(monkeypatch):
    """Verify reaction activity previews respect active-conversation presence and unreact."""
    monkeypatch.setattr(get_settings(), "meta_app_secret", "")
    client = TestClient(app)
    org_id = _register_with_org(client, "ig_preview", "IG Preview Org")
    sender_id = f"ig_user_preview_{uuid.uuid4().hex[:8]}"
    mid = f"m_preview_msg_{uuid.uuid4().hex[:8]}"

    # Seed incoming message
    client.post(
        f"/api/v1/webhooks/instagram/{org_id}",
        json={
            "object": "instagram",
            "entry": [
                {
                    "id": "ig_page_1",
                    "messaging": [
                        {
                            "sender": {"id": sender_id},
                            "recipient": {"id": "ig_page_1"},
                            "timestamp": 1730000100000,
                            "message": {"mid": mid, "text": "Hello from customer"},
                        }
                    ],
                }
            ],
        },
    )
    convs = client.get(f"/api/v1/organizations/{org_id}/conversations").json()["items"]
    conv_id = convs[0]["id"]
    initial_msg_count = len(
        client.get(f"/api/v1/organizations/{org_id}/conversations/{conv_id}").json()["messages"]
    )

    # Case 1: Conversation is NOT open -> preview updates, unread increments, no fake Message row
    res = client.post(
        f"/api/v1/webhooks/instagram/{org_id}",
        json={
            "object": "instagram",
            "entry": [
                {
                    "id": "ig_page_1",
                    "messaging": [
                        {
                            "sender": {"id": sender_id},
                            "recipient": {"id": "ig_page_1"},
                            "timestamp": 1730000105000,
                            "reaction": {"mid": mid, "action": "react", "reaction": "love", "emoji": "❤️"},
                        }
                    ],
                }
            ],
        },
    )
    assert res.status_code == 200
    conv_after_closed = client.get(f"/api/v1/organizations/{org_id}/conversations").json()["items"][0]
    assert conv_after_closed["last_message_preview"] == "Reacted ❤️ to a message"
    assert conv_after_closed["unread_count"] == 2
    detail_after_closed = client.get(f"/api/v1/organizations/{org_id}/conversations/{conv_id}").json()
    assert len(detail_after_closed["messages"]) == initial_msg_count

    # Unreact restores preview to latest actual message content
    res_unreact = client.post(
        f"/api/v1/webhooks/instagram/{org_id}",
        json={
            "object": "instagram",
            "entry": [
                {
                    "id": "ig_page_1",
                    "messaging": [
                        {
                            "sender": {"id": sender_id},
                            "recipient": {"id": "ig_page_1"},
                            "timestamp": 1730000106000,
                            "reaction": {"mid": mid, "action": "unreact"},
                        }
                    ],
                }
            ],
        },
    )
    assert res_unreact.status_code == 200
    conv_after_unreact = client.get(f"/api/v1/organizations/{org_id}/conversations").json()["items"][0]
    assert conv_after_unreact["last_message_preview"] == "Hello from customer"

    # Case 2: Owner IS viewing this conversation via WebSocket presence
    with client.websocket_connect(f"/api/v1/ws/organizations/{org_id}") as ws:
        hello = ws.receive_json()
        assert hello["type"] == "connection.established"
        ws.send_json({"type": "presence.active_conversation", "conversation_id": conv_id})
        # Send a ping to ensure the presence frame has been processed by the server loop
        ws.send_text("ping")
        assert ws.receive_json() == {"type": "pong"}

        res_open = client.post(
            f"/api/v1/webhooks/instagram/{org_id}",
            json={
                "object": "instagram",
                "entry": [
                    {
                        "id": "ig_page_1",
                        "messaging": [
                            {
                                "sender": {"id": sender_id},
                                "recipient": {"id": "ig_page_1"},
                                "timestamp": 1730000107000,
                                "reaction": {"mid": mid, "action": "react", "reaction": "laugh", "emoji": "😂"},
                            }
                        ],
                    }
                ],
            },
        )
        assert res_open.status_code == 200

        # WebSocket receives message.reaction_updated
        ws_event = ws.receive_json()
        assert ws_event["type"] == "message.reaction_updated"
        assert ws_event["conversation_id"] == conv_id

        # Preview and unread_count were NOT overwritten while viewing
        conv_while_open = client.get(f"/api/v1/organizations/{org_id}/conversations").json()["items"][0]
        assert conv_while_open["last_message_preview"] == "Hello from customer"
        assert conv_while_open["unread_count"] == 2

        # Reaction WAS persisted on the message without adding fake messages
        detail_while_open = client.get(f"/api/v1/organizations/{org_id}/conversations/{conv_id}").json()
        assert len(detail_while_open["messages"]) == initial_msg_count
        assert detail_while_open["messages"][0]["reactions"][0]["emoji"] == "😂"

        # Owner switches away (conversation_id: None) -> next reaction updates preview again
        ws.send_json({"type": "presence.active_conversation", "conversation_id": None})
        ws.send_text("ping")
        assert ws.receive_json() == {"type": "pong"}

        res_switched = client.post(
            f"/api/v1/webhooks/instagram/{org_id}",
            json={
                "object": "instagram",
                "entry": [
                    {
                        "id": "ig_page_1",
                        "messaging": [
                            {
                                "sender": {"id": sender_id},
                                "recipient": {"id": "ig_page_1"},
                                "timestamp": 1730000108000,
                                "reaction": {"mid": mid, "action": "react", "reaction": "like", "emoji": "👍"},
                            }
                        ],
                    }
                ],
            },
        )
        assert res_switched.status_code == 200
        conv_after_switch = client.get(f"/api/v1/organizations/{org_id}/conversations").json()["items"][0]
        assert conv_after_switch["last_message_preview"] == "Reacted 👍 to a message"
        assert conv_after_switch["unread_count"] == 3
        detail_after_switch = client.get(f"/api/v1/organizations/{org_id}/conversations/{conv_id}").json()
        assert len(detail_after_switch["messages"]) == initial_msg_count


def test_instagram_reaction_unread_clears_on_open_and_preserves_other_conversations(monkeypatch):
    """Two reactions while closed -> open clears unread_count to 0 -> open reaction does not increment -> switch away increments again; other conv unaffected."""
    monkeypatch.setattr(get_settings(), "meta_app_secret", "")
    client = TestClient(app)
    org_id = _register_with_org(client, "ig_unread_clr", "IG Unread Clear Org")

    # Seed conversation A and conversation B
    sender_a = f"ig_sender_a_{uuid.uuid4().hex[:8]}"
    mid_a = f"m_a_{uuid.uuid4().hex[:8]}"
    sender_b = f"ig_sender_b_{uuid.uuid4().hex[:8]}"
    mid_b = f"m_b_{uuid.uuid4().hex[:8]}"

    for sender, mid, text, ts in (
        (sender_a, mid_a, "Customer A message", 1730000200000),
        (sender_b, mid_b, "Customer B message", 1730000201000),
    ):
        client.post(
            f"/api/v1/webhooks/instagram/{org_id}",
            json={
                "object": "instagram",
                "entry": [
                    {
                        "id": "ig_page_1",
                        "messaging": [
                            {
                                "sender": {"id": sender},
                                "recipient": {"id": "ig_page_1"},
                                "timestamp": ts,
                                "message": {"mid": mid, "text": text},
                            }
                        ],
                    }
                ],
            },
        )

    convs = client.get(f"/api/v1/organizations/{org_id}/conversations").json()["items"]
    conv_a = next(c for c in convs if c["last_message_preview"] == "Customer A message")
    conv_b = next(c for c in convs if c["last_message_preview"] == "Customer B message")

    # Mark conv A read first so we start from unread_count == 0
    assert (
        client.patch(
            f"/api/v1/organizations/{org_id}/conversations/{conv_a['id']}/read",
            json={"unread": False},
        ).json()["unread_count"]
        == 0
    )

    # Two reactions on conv A while closed -> unread_count == 2
    for idx, (reaction, emoji) in enumerate((("love", "❤️"), ("laugh", "😂"))):
        client.post(
            f"/api/v1/webhooks/instagram/{org_id}",
            json={
                "object": "instagram",
                "entry": [
                    {
                        "id": "ig_page_1",
                        "messaging": [
                            {
                                "sender": {"id": sender_a},
                                "recipient": {"id": "ig_page_1"},
                                "timestamp": 1730000205000 + idx * 1000,
                                "reaction": {"mid": mid_a, "action": "react", "reaction": reaction, "emoji": emoji},
                            }
                        ],
                    }
                ],
            },
        )

    convs = client.get(f"/api/v1/organizations/{org_id}/conversations").json()["items"]
    conv_a_state = next(c for c in convs if c["id"] == conv_a["id"])
    conv_b_state = next(c for c in convs if c["id"] == conv_b["id"])
    assert conv_a_state["unread_count"] == 2
    assert conv_a_state["last_message_preview"] == "Reacted 😂 to a message"
    assert conv_b_state["unread_count"] == 1

    # Owner opens conv A -> marks read (unread_count = 0) and sets WS active presence
    with client.websocket_connect(f"/api/v1/ws/organizations/{org_id}") as ws:
        assert ws.receive_json()["type"] == "connection.established"
        ws.send_json({"type": "presence.active_conversation", "conversation_id": conv_a["id"]})
        ws.send_text("ping")
        assert ws.receive_json() == {"type": "pong"}

        res_read = client.patch(
            f"/api/v1/organizations/{org_id}/conversations/{conv_a['id']}/read",
            json={"unread": False},
        )
        assert res_read.status_code == 200
        assert res_read.json()["unread_count"] == 0
        # Consume conversation.updated WS event
        assert ws.receive_json()["type"] == "conversation.updated"

        # Preview remains "Reacted 😂 to a message", unread_count is 0, conv B still has unread_count == 1
        convs = client.get(f"/api/v1/organizations/{org_id}/conversations").json()["items"]
        conv_a_state = next(c for c in convs if c["id"] == conv_a["id"])
        conv_b_state = next(c for c in convs if c["id"] == conv_b["id"])
        assert conv_a_state["unread_count"] == 0
        assert conv_a_state["last_message_preview"] == "Reacted 😂 to a message"
        assert conv_b_state["unread_count"] == 1

        # New reaction while conv A is open -> unread_count stays 0
        client.post(
            f"/api/v1/webhooks/instagram/{org_id}",
            json={
                "object": "instagram",
                "entry": [
                    {
                        "id": "ig_page_1",
                        "messaging": [
                            {
                                "sender": {"id": sender_a},
                                "recipient": {"id": "ig_page_1"},
                                "timestamp": 1730000210000,
                                "reaction": {"mid": mid_a, "action": "react", "reaction": "like", "emoji": "👍"},
                            }
                        ],
                    }
                ],
            },
        )
        assert ws.receive_json()["type"] == "message.reaction_updated"
        convs = client.get(f"/api/v1/organizations/{org_id}/conversations").json()["items"]
        assert next(c for c in convs if c["id"] == conv_a["id"])["unread_count"] == 0

        # Owner switches to conv B -> subsequent reaction on conv A increments unread_count again
        ws.send_json({"type": "presence.active_conversation", "conversation_id": conv_b["id"]})
        ws.send_text("ping")
        assert ws.receive_json() == {"type": "pong"}

        client.post(
            f"/api/v1/webhooks/instagram/{org_id}",
            json={
                "object": "instagram",
                "entry": [
                    {
                        "id": "ig_page_1",
                        "messaging": [
                            {
                                "sender": {"id": sender_a},
                                "recipient": {"id": "ig_page_1"},
                                "timestamp": 1730000215000,
                                "reaction": {"mid": mid_a, "action": "react", "reaction": "wow", "emoji": "😮"},
                            }
                        ],
                    }
                ],
            },
        )
        convs = client.get(f"/api/v1/organizations/{org_id}/conversations").json()["items"]
        assert next(c for c in convs if c["id"] == conv_a["id"])["unread_count"] == 1
        assert next(c for c in convs if c["id"] == conv_b["id"])["unread_count"] == 1


def test_owner_instagram_reactions_real_mode_lifecycle_webhook_dedup_and_error(monkeypatch):
    """Verify owner react, change, unreact, customer coexistence, webhook dedup, and Meta error handling."""
    import app.integrations.instagram.adapter as ig_adapter_module

    monkeypatch.setattr(get_settings(), "meta_app_secret", "")
    monkeypatch.setattr(get_settings(), "integration_mode", "real")
    client = TestClient(app)
    org_id = _register_with_org(client, "ig_owner_rx", "IG Owner Rx Org")

    # Configure Instagram credentials for the org
    ig_account_id = "178414999888777"
    cfg = client.put(
        f"/api/v1/organizations/{org_id}/integrations/instagram",
        json={
            "instagram_account_id": ig_account_id,
            "access_token": "test_ig_token_xyz",
            "mode": "real",
        },
    )
    assert cfg.status_code == 200

    # Receive inbound customer message
    sender_id = f"ig_cust_{uuid.uuid4().hex[:8]}"
    inbound_mid = f"ig_in_mid_{uuid.uuid4().hex[:8]}"
    client.post(
        f"/api/v1/webhooks/instagram/{org_id}",
        json={
            "object": "instagram",
            "entry": [
                {
                    "id": ig_account_id,
                    "messaging": [
                        {
                            "sender": {"id": sender_id},
                            "recipient": {"id": ig_account_id},
                            "timestamp": 1730000300000,
                            "message": {"mid": inbound_mid, "text": "Great service!"},
                        }
                    ],
                }
            ],
        },
    )
    convs = client.get(f"/api/v1/organizations/{org_id}/conversations").json()["items"]
    conv_id = convs[0]["id"]
    detail = client.get(f"/api/v1/organizations/{org_id}/conversations/{conv_id}").json()
    msg_id = detail["messages"][0]["id"]

    # Mark conversation read so unread_count == 0
    client.patch(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/read",
        json={"unread": False},
    )

    captured_calls: list[dict] = []
    next_status = {"code": 200, "body": {"recipient_id": sender_id}}

    class _MockAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, headers=None, json=None):
            captured_calls.append({"url": url, "json": json})

            class _Resp:
                status_code = next_status["code"]

                def json(self):
                    return next_status["body"]

            return _Resp()

    monkeypatch.setattr(ig_adapter_module.httpx, "AsyncClient", _MockAsyncClient)

    # 1. Owner reacts with love (❤️)
    res1 = client.post(
        f"/api/v1/organizations/{org_id}/messages/{msg_id}/reactions",
        json={"action": "react", "reaction": "love", "emoji": "❤️"},
    )
    assert res1.status_code == 200
    assert len(res1.json()) == 1
    assert res1.json()[0]["emoji"] == "❤️"
    assert res1.json()[0]["reactor_platform_id"] == ig_account_id
    assert captured_calls[-1]["url"] == f"https://graph.facebook.com/v27.0/{ig_account_id}/messages"
    assert captured_calls[-1]["json"] == {
        "recipient": {"id": sender_id},
        "sender_action": "react",
        "payload": {"message_id": inbound_mid, "reaction": "love"},
    }

    # 2. Unsupported outbound reaction (e.g. haha / 😂) is rejected with HTTP 400 before calling Meta
    calls_before = len(captured_calls)
    res2 = client.post(
        f"/api/v1/organizations/{org_id}/messages/{msg_id}/reactions",
        json={"action": "react", "reaction": "haha", "emoji": "😂"},
    )
    assert res2.status_code == 400
    assert len(captured_calls) == calls_before
    # Existing owner reaction (❤️) remains intact
    detail_after_reject = client.get(f"/api/v1/organizations/{org_id}/conversations/{conv_id}").json()
    assert len(detail_after_reject["messages"][0]["reactions"]) == 1
    assert detail_after_reject["messages"][0]["reactions"][0]["emoji"] == "❤️"

    # 3. Customer reacts with like (👍) — coexists with owner reaction
    client.post(
        f"/api/v1/webhooks/instagram/{org_id}",
        json={
            "object": "instagram",
            "entry": [
                {
                    "id": ig_account_id,
                    "messaging": [
                        {
                            "sender": {"id": sender_id},
                            "recipient": {"id": ig_account_id},
                            "timestamp": 1730000305000,
                            "reaction": {"mid": inbound_mid, "action": "react", "reaction": "like", "emoji": "👍"},
                        }
                    ],
                }
            ],
        },
    )
    detail = client.get(f"/api/v1/organizations/{org_id}/conversations/{conv_id}").json()
    assert len(detail["messages"][0]["reactions"]) == 2

    # 4. Meta echoes owner's reaction via webhook — deduplicated, does NOT bump unread_count
    client.patch(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/read",
        json={"unread": False},
    )
    client.post(
        f"/api/v1/webhooks/instagram/{org_id}",
        json={
            "object": "instagram",
            "entry": [
                {
                    "id": ig_account_id,
                    "messaging": [
                        {
                            "sender": {"id": ig_account_id},
                            "recipient": {"id": sender_id},
                            "timestamp": 1730000306000,
                            "reaction": {"mid": inbound_mid, "action": "react", "reaction": "love", "emoji": "❤️"},
                        }
                    ],
                }
            ],
        },
    )
    detail = client.get(f"/api/v1/organizations/{org_id}/conversations/{conv_id}").json()
    assert len(detail["messages"][0]["reactions"]) == 2
    assert detail["conversation"]["unread_count"] == 0

    # 5. Owner removes reaction (unreact) — customer reaction remains
    res3 = client.post(
        f"/api/v1/organizations/{org_id}/messages/{msg_id}/reactions",
        json={"action": "unreact"},
    )
    assert res3.status_code == 200
    assert len(res3.json()) == 1
    assert res3.json()[0]["reactor_platform_id"] == sender_id
    assert captured_calls[-1]["json"] == {
        "recipient": {"id": sender_id},
        "sender_action": "unreact",
        "payload": {"message_id": inbound_mid},
    }

    # 6. Meta API rejects reaction (HTTP 400) -> returns 502, logs sanitized Meta error fields, and does NOT persist
    next_status["code"] = 400
    next_status["body"] = {
        "error": {
            "message": "Invalid parameter",
            "type": "OAuthException",
            "code": 100,
            "error_subcode": 2534014,
            "error_user_title": "Invalid Reaction",
            "error_user_msg": "Reaction not allowed",
            "fbtrace_id": "trace_abc123",
        }
    }
    res_err = client.post(
        f"/api/v1/organizations/{org_id}/messages/{msg_id}/reactions",
        json={"action": "react", "reaction": "love", "emoji": "❤️"},
    )
    assert res_err.status_code == 502
    assert "Invalid parameter" in res_err.json()["detail"]
    detail = client.get(f"/api/v1/organizations/{org_id}/conversations/{conv_id}").json()
    assert len(detail["messages"][0]["reactions"]) == 1


def test_meta_outbound_reaction_mapping_unit():
    """Verify explicit emoji/identifier mapping to Meta Send API reaction values."""
    from app.integrations.instagram.adapter import resolve_meta_outbound_reaction

    assert resolve_meta_outbound_reaction("love") == ("love", "❤️")
    assert resolve_meta_outbound_reaction("LOVE") == ("love", "❤️")
    assert resolve_meta_outbound_reaction("heart") == ("love", "❤️")
    assert resolve_meta_outbound_reaction(None, "❤️") == ("love", "❤️")
    assert resolve_meta_outbound_reaction("haha", "😂") is None
    assert resolve_meta_outbound_reaction("like", "👍") is None
    assert resolve_meta_outbound_reaction("angry", "😡") is None
    assert resolve_meta_outbound_reaction("😂") is None
