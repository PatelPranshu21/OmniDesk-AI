import uuid

from fastapi.testclient import TestClient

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


def test_crm_directory_detail_update_and_isolation() -> None:
    client_a = TestClient(app)
    client_b = TestClient(app)

    org_a = _register_with_org(client_a, "crm_a", "CRM Org A")
    _register_with_org(client_b, "crm_b", "CRM Org B")

    assert client_a.post(f"/api/v1/organizations/{org_a}/mock/seed").status_code == 200

    # List all customers
    all_cust = client_a.get(f"/api/v1/organizations/{org_a}/customers")
    assert all_cust.status_code == 200
    assert all_cust.json()["total"] == 5

    # Filter by platform
    wa_cust = client_a.get(f"/api/v1/organizations/{org_a}/customers?platform=whatsapp").json()
    ig_cust = client_a.get(f"/api/v1/organizations/{org_a}/customers?platform=instagram").json()
    assert wa_cust["total"] == 3
    assert ig_cust["total"] == 2

    # Search by name
    priya = client_a.get(f"/api/v1/organizations/{org_a}/customers?search=Priya").json()
    assert priya["total"] == 1
    customer_id = priya["items"][0]["id"]

    # Get customer detail & conversation history
    detail = client_a.get(f"/api/v1/organizations/{org_a}/customers/{customer_id}")
    assert detail.status_code == 200
    assert detail.json()["customer"]["display_name"] == "Priya Sharma"
    assert len(detail.json()["conversations"]) == 1

    # Update customer contact info
    updated = client_a.patch(
        f"/api/v1/organizations/{org_a}/customers/{customer_id}",
        json={"email": "priya.updated@example.com"},
    )
    assert updated.status_code == 200
    assert updated.json()["customer"]["email"] == "priya.updated@example.com"

    # Strict tenant isolation
    assert client_b.get(f"/api/v1/organizations/{org_a}/customers").status_code == 403
    assert client_b.get(f"/api/v1/organizations/{org_a}/customers/{customer_id}").status_code == 403


def test_analytics_overview_and_csv_export() -> None:
    client_a = TestClient(app)
    client_b = TestClient(app)

    org_a = _register_with_org(client_a, "an_a", "Analytics Org A")
    _register_with_org(client_b, "an_b", "Analytics Org B")

    assert client_a.post(f"/api/v1/organizations/{org_a}/mock/seed").status_code == 200

    overview = client_a.get(f"/api/v1/organizations/{org_a}/analytics/overview?days=30")
    assert overview.status_code == 200
    data = overview.json()
    assert data["total_conversations"] == 5
    assert data["open_conversations"] == 3
    assert data["pending_conversations"] == 1
    assert data["resolved_conversations"] == 1
    assert data["total_customers"] == 5
    assert data["total_messages"] >= 10
    assert len(data["channel_breakdown"]) == 2
    assert len(data["agent_performance"]) == 1

    # CSV export
    csv_res = client_a.get(f"/api/v1/organizations/{org_a}/analytics/export.csv?days=30")
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.headers["content-type"]
    assert "Total Conversations,5" in csv_res.text

    # Strict tenant isolation
    assert client_b.get(f"/api/v1/organizations/{org_a}/analytics/overview").status_code == 403
    assert client_b.get(f"/api/v1/organizations/{org_a}/analytics/export.csv").status_code == 403


def test_analytics_status_transitions_and_multi_org_isolation() -> None:
    client_a = TestClient(app)
    client_b = TestClient(app)

    org_a = _register_with_org(client_a, "st_a", "Status Org A")
    org_b = _register_with_org(client_b, "st_b", "Status Org B")

    assert client_a.post(f"/api/v1/organizations/{org_a}/mock/seed").status_code == 200
    assert client_b.post(f"/api/v1/organizations/{org_b}/mock/seed").status_code == 200

    # Baseline for Org A: 3 open, 1 pending, 1 resolved
    base_a = client_a.get(f"/api/v1/organizations/{org_a}/analytics/overview?days=30").json()
    assert base_a["open_conversations"] == 3
    assert base_a["pending_conversations"] == 1
    assert base_a["resolved_conversations"] == 1

    # Pick an open conversation in Org A
    open_convs = client_a.get(f"/api/v1/organizations/{org_a}/conversations?status=open").json()["items"]
    conv_id = open_convs[0]["id"]

    # Open -> Pending
    assert (
        client_a.patch(
            f"/api/v1/organizations/{org_a}/conversations/{conv_id}/status",
            json={"status": "pending"},
        ).status_code
        == 200
    )
    after_pending = client_a.get(f"/api/v1/organizations/{org_a}/analytics/overview?days=30").json()
    assert after_pending["open_conversations"] == 2
    assert after_pending["pending_conversations"] == 2
    assert after_pending["resolved_conversations"] == 1
    assert after_pending["total_conversations"] == 5

    # Pending -> Resolved
    assert (
        client_a.patch(
            f"/api/v1/organizations/{org_a}/conversations/{conv_id}/status",
            json={"status": "resolved"},
        ).status_code
        == 200
    )
    after_resolved = client_a.get(f"/api/v1/organizations/{org_a}/analytics/overview?days=30").json()
    assert after_resolved["open_conversations"] == 2
    assert after_resolved["pending_conversations"] == 1
    assert after_resolved["resolved_conversations"] == 2
    assert after_resolved["total_conversations"] == 5

    # Org B counts remain completely unchanged
    base_b = client_b.get(f"/api/v1/organizations/{org_b}/analytics/overview?days=30").json()
    assert base_b["open_conversations"] == 3
    assert base_b["pending_conversations"] == 1
    assert base_b["resolved_conversations"] == 1
