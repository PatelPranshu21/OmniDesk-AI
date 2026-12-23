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


def test_security_headers_present() -> None:
    client = TestClient(app)
    res = client.get("/api/v1/health")
    assert res.headers.get("X-Content-Type-Options") == "nosniff"
    assert res.headers.get("X-Frame-Options") == "DENY"
    assert res.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"


def test_attachment_upload_validation_and_tenant_isolation() -> None:
    client_a = TestClient(app)
    client_b = TestClient(app)

    org_a = _register_with_org(client_a, "att_a", "Att Org A")
    _register_with_org(client_b, "att_b", "Att Org B")

    inbound = client_a.post(
        f"/api/v1/organizations/{org_a}/mock/inbound",
        json={
            "platform": "whatsapp",
            "customer_name": "Attachment Tester",
            "platform_user_id": "wa_att_01",
            "content": "Sending a receipt",
        },
    )
    assert inbound.status_code == 201
    msg_id = inbound.json()["id"]

    # Reject disallowed MIME type
    bad_upload = client_a.post(
        f"/api/v1/organizations/{org_a}/messages/{msg_id}/attachments",
        files={"file": ("malware.exe", b"MZ...", "application/x-msdownload")},
    )
    assert bad_upload.status_code == 400

    # Accept valid text attachment
    ok_upload = client_a.post(
        f"/api/v1/organizations/{org_a}/messages/{msg_id}/attachments",
        files={"file": ("receipt.txt", b"Order #12345 Paid", "text/plain")},
    )
    assert ok_upload.status_code == 201
    att_id = ok_upload.json()["id"]

    # Org A can download
    dl_a = client_a.get(f"/api/v1/organizations/{org_a}/attachments/{att_id}")
    assert dl_a.status_code == 200
    assert dl_a.content == b"Order #12345 Paid"

    # Org B is blocked (403)
    dl_b = client_b.get(f"/api/v1/organizations/{org_a}/attachments/{att_id}")
    assert dl_b.status_code == 403
