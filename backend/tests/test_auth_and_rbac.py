"""Tests for Argon2id auth, Access/Refresh rotation, single-session conflicts, and RBAC."""

from __future__ import annotations

from httpx import AsyncClient

from app.core.security import hash_password_sync, verify_password_sync
from tests.conftest import login_as


def test_argon2id_hashing() -> None:
    hashed = hash_password_sync("StrongPass!123")
    assert hashed.startswith("$argon2id$")
    assert verify_password_sync("StrongPass!123", hashed)
    assert not verify_password_sync("WrongPass!123", hashed)


async def test_login_conflict_force_login_and_refresh_rotation(client: AsyncClient) -> None:
    # Initial login succeeds
    r1 = await client.post(
        "/api/v1/auth/login", json={"username": "admin", "password": "Admin@123"}
    )
    assert r1.status_code == 200
    data1 = r1.json()
    assert data1["access_token"]
    assert data1["refresh_token"]

    # Second login returns 409 conflict
    r2 = await client.post(
        "/api/v1/auth/login", json={"username": "admin", "password": "Admin@123"}
    )
    assert r2.status_code == 409
    assert r2.json()["code"] == "SESSION_CONFLICT"

    # Force login kicks first session
    r3 = await client.post(
        "/api/v1/auth/force-login", json={"username": "admin", "password": "Admin@123"}
    )
    assert r3.status_code == 200
    data3 = r3.json()

    # Old access token rejected with SESSION_REVOKED
    me_old = await client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {data1['access_token']}"}
    )
    assert me_old.status_code == 401
    assert me_old.json()["code"] == "SESSION_REVOKED"

    # Old refresh token rejected
    rf_old = await client.post(
        "/api/v1/auth/refresh", json={"refresh_token": data1["refresh_token"]}
    )
    assert rf_old.status_code == 401
    assert rf_old.json()["code"] == "SESSION_REVOKED"

    # Current refresh token rotates cleanly
    rf_new = await client.post(
        "/api/v1/auth/refresh", json={"refresh_token": data3["refresh_token"]}
    )
    assert rf_new.status_code == 200
    data4 = rf_new.json()
    assert data4["access_token"] != data3["access_token"]
    assert data4["refresh_token"] != data3["refresh_token"]

    me_new = await client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {data4['access_token']}"}
    )
    assert me_new.status_code == 200
    assert me_new.json()["role"] == "super_admin"


async def test_employee_rbac_blocks_admin_endpoints(client: AsyncClient) -> None:
    admin_auth = await login_as(client)
    hdr = {"Authorization": f"Bearer {admin_auth['access_token']}"}

    create_resp = await client.post(
        "/api/v1/users",
        headers=hdr,
        json={
            "username": "alice",
            "password": "Alice@1234",
            "display_name": "Alice",
            "role": "employee",
        },
    )
    assert create_resp.status_code == 201

    emp_auth = await login_as(client, username="alice", password="Alice@1234")
    emp_hdr = {"Authorization": f"Bearer {emp_auth['access_token']}"}

    assert (await client.get("/api/v1/users", headers=emp_hdr)).status_code == 403
    assert (await client.get("/api/v1/mcp/servers", headers=emp_hdr)).status_code == 403
    assert (await client.get("/api/v1/audit/logs", headers=emp_hdr)).status_code == 403
    assert (await client.get("/api/v1/agent/config", headers=emp_hdr)).status_code == 403
