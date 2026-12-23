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


def test_quick_replies_and_templates_crud_and_isolation() -> None:
    client_a = TestClient(app)
    client_b = TestClient(app)

    org_a = _register_with_org(client_a, "cmp_a", "Composer Org A")
    _register_with_org(client_b, "cmp_b", "Composer Org B")

    # Quick replies default seeding + create + delete
    qr_list = client_a.get(f"/api/v1/organizations/{org_a}/quick-replies")
    assert qr_list.status_code == 200
    assert len(qr_list.json()) >= 3

    created_qr = client_a.post(
        f"/api/v1/organizations/{org_a}/quick-replies",
        json={"shortcut": "/refund", "title": "Refund Policy", "content": "Refunds take 3-5 days."},
    )
    assert created_qr.status_code == 201
    qr_id = created_qr.json()["id"]

    # Edit quick reply
    edited_qr = client_a.patch(
        f"/api/v1/organizations/{org_a}/quick-replies/{qr_id}",
        json={"shortcut": "/refund", "title": "Refund Updated", "content": "Refunds take 2-3 days."},
    )
    assert edited_qr.status_code == 200
    assert edited_qr.json()["title"] == "Refund Updated"

    # Tenant isolation
    assert client_b.get(f"/api/v1/organizations/{org_a}/quick-replies").status_code == 403
    assert client_b.delete(f"/api/v1/organizations/{org_a}/quick-replies/{qr_id}").status_code == 403
    assert client_a.delete(f"/api/v1/organizations/{org_a}/quick-replies/{qr_id}").status_code == 204

    # Templates default seeding + create + edit + delete
    tpl_list = client_a.get(f"/api/v1/organizations/{org_a}/templates")
    assert tpl_list.status_code == 200
    assert len(tpl_list.json()) >= 3

    created_tpl = client_a.post(
        f"/api/v1/organizations/{org_a}/templates",
        json={"name": "VIP Welcome", "category": "support", "content": "Welcome to VIP support!"},
    )
    assert created_tpl.status_code == 201
    tpl_id = created_tpl.json()["id"]

    edited_tpl = client_a.patch(
        f"/api/v1/organizations/{org_a}/templates/{tpl_id}",
        json={"name": "VIP Priority", "category": "billing", "content": "Priority VIP support!"},
    )
    assert edited_tpl.status_code == 200
    assert edited_tpl.json()["name"] == "VIP Priority"

    assert client_b.get(f"/api/v1/organizations/{org_a}/templates").status_code == 403
    assert client_a.delete(f"/api/v1/organizations/{org_a}/templates/{tpl_id}").status_code == 204
