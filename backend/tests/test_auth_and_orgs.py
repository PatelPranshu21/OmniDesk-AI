import uuid

from fastapi.testclient import TestClient

from app.main import app


def _unique_email(prefix: str = "user") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}@example.com"


def test_register_login_refresh_logout_flow() -> None:
    client = TestClient(app)
    email = _unique_email("owner")
    password = "StrongPassword123!"

    # Register with initial workspace
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": "Alice Owner",
            "password": password,
            "organization_name": "Acme Support",
        },
    )
    assert reg.status_code == 201
    data = reg.json()
    assert data["user"]["email"] == email
    assert len(data["organizations"]) == 1
    assert data["organizations"][0]["name"] == "Acme Support"
    assert data["organizations"][0]["role"] == "owner"

    # Duplicate email rejected
    dup = client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": "Alice Dup", "password": password},
    )
    assert dup.status_code == 409

    # /me works with HttpOnly cookie
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["user"]["email"] == email

    # Refresh rotates session
    ref = client.post("/api/v1/auth/refresh")
    assert ref.status_code == 200
    assert ref.json()["user"]["email"] == email

    # Logout clears cookies and revokes refresh token
    out = client.post("/api/v1/auth/logout")
    assert out.status_code == 200

    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.post("/api/v1/auth/refresh").status_code == 401

    # Invalid password rejected
    bad_login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "WrongPassword!"},
    )
    assert bad_login.status_code == 401

    # Valid login succeeds
    good_login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert good_login.status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 200


def test_organization_isolation_and_rbac() -> None:
    owner_client = TestClient(app)
    agent_client = TestClient(app)
    outsider_client = TestClient(app)

    owner_email = _unique_email("org_owner")
    agent_email = _unique_email("org_agent")
    outsider_email = _unique_email("outsider")
    password = "SecurePassword123!"

    # Register three distinct users
    res_owner = owner_client.post(
        "/api/v1/auth/register",
        json={
            "email": owner_email,
            "full_name": "Owner User",
            "password": password,
            "organization_name": "Alpha Corp",
        },
    )
    assert res_owner.status_code == 201
    org_a_id = res_owner.json()["organizations"][0]["id"]

    assert (
        agent_client.post(
            "/api/v1/auth/register",
            json={"email": agent_email, "full_name": "Agent User", "password": password},
        ).status_code
        == 201
    )

    assert (
        outsider_client.post(
            "/api/v1/auth/register",
            json={
                "email": outsider_email,
                "full_name": "Outsider User",
                "password": password,
                "organization_name": "Beta Corp",
            },
        ).status_code
        == 201
    )

    # Strict tenant isolation: outsider cannot access Alpha Corp
    assert outsider_client.get(f"/api/v1/organizations/{org_a_id}").status_code == 403
    assert outsider_client.get(f"/api/v1/organizations/{org_a_id}/members").status_code == 403
    assert (
        outsider_client.post(
            f"/api/v1/organizations/{org_a_id}/members",
            json={"email": agent_email, "role": "agent"},
        ).status_code
        == 403
    )

    # Owner adds Agent User as 'agent'
    add_res = owner_client.post(
        f"/api/v1/organizations/{org_a_id}/members",
        json={"email": agent_email, "role": "agent"},
    )
    assert add_res.status_code == 201
    agent_member_id = add_res.json()["id"]
    assert add_res.json()["role"] == "agent"

    # Agent can view org and members, but cannot add members or change roles
    assert agent_client.get(f"/api/v1/organizations/{org_a_id}").status_code == 200
    assert agent_client.get(f"/api/v1/organizations/{org_a_id}/members").status_code == 200
    assert (
        agent_client.post(
            f"/api/v1/organizations/{org_a_id}/members",
            json={"email": outsider_email, "role": "agent"},
        ).status_code
        == 403
    )
    assert (
        agent_client.patch(
            f"/api/v1/organizations/{org_a_id}/members/{agent_member_id}",
            json={"role": "admin"},
        ).status_code
        == 403
    )

    # Owner promotes Agent to Admin
    promote = owner_client.patch(
        f"/api/v1/organizations/{org_a_id}/members/{agent_member_id}",
        json={"role": "admin"},
    )
    assert promote.status_code == 200
    assert promote.json()["role"] == "admin"

    # Admin can add a member, but still cannot change roles (Owner-only)
    add_outsider = agent_client.post(
        f"/api/v1/organizations/{org_a_id}/members",
        json={"email": outsider_email, "role": "agent"},
    )
    assert add_outsider.status_code == 201
    assert (
        agent_client.patch(
            f"/api/v1/organizations/{org_a_id}/members/{add_outsider.json()['id']}",
            json={"role": "admin"},
        ).status_code
        == 403
    )

    # Cannot demote the last owner
    members = owner_client.get(f"/api/v1/organizations/{org_a_id}/members").json()
    owner_member = next(m for m in members if m["email"] == owner_email)
    demote_last_owner = owner_client.patch(
        f"/api/v1/organizations/{org_a_id}/members/{owner_member['id']}",
        json={"role": "admin"},
    )
    assert demote_last_owner.status_code == 400


def test_forgot_password_dev_mode() -> None:
    client = TestClient(app)
    res = client.post(
        "/api/v1/auth/forgot-password",
        json={"email": "anyone@example.com"},
    )
    assert res.status_code == 200
    assert res.json()["email_delivery_configured"] is False
