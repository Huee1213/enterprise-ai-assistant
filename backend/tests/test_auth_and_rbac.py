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


async def test_permissions_catalog_templates_and_admin_creation(client: AsyncClient) -> None:
    from app.core.permissions import ALL_PERMISSIONS

    super_auth = await login_as(client)
    hdr = {"Authorization": f"Bearer {super_auth['access_token']}"}

    cat_resp = await client.get("/api/v1/auth/permissions", headers=hdr)
    assert cat_resp.status_code == 200
    cat = cat_resp.json()
    assert len(cat["groups"]) == 11
    total_perms = sum(len(g["perms"]) for g in cat["groups"])
    assert total_perms == 21
    assert len(cat["templates"]) == 5
    for tpl in cat["templates"]:
        assert tpl["key"] and tpl["label"] and tpl["permissions"]
        assert set(tpl["permissions"]).issubset(set(ALL_PERMISSIONS))

    # Create admin with department, quota, and template permissions
    tpl_kb = next(t for t in cat["templates"] if t["key"] == "kb_admin")
    create_resp = await client.post(
        "/api/v1/auth/admins",
        headers=hdr,
        json={
            "username": "kb_mgr",
            "password": "Strong@1234",
            "display_name": "知识库管理员",
            "department": "知识工程部",
            "permissions": tpl_kb["permissions"],
            "monthly_token_quota": 500_000,
            "quota_enforce": True,
        },
    )
    assert create_resp.status_code == 200, create_resp.text
    adm = create_resp.json()
    assert adm["role"] == "admin"
    assert adm["department"] == "知识工程部"
    assert adm["monthly_token_quota"] == 500_000
    assert adm["quota_enforce"] is True
    assert set(adm["permissions"]) == set(tpl_kb["permissions"])


async def test_hierarchy_demotion_force_logout_and_batch_update(client: AsyncClient) -> None:
    super_auth = await login_as(client)
    super_hdr = {"Authorization": f"Bearer {super_auth['access_token']}"}
    super_id = super_auth["user"]["id"]

    # Create sub-admin with users.view + users.edit
    r_sub = await client.post(
        "/api/v1/auth/admins",
        headers=super_hdr,
        json={
            "username": "sub_admin",
            "password": "SubAdmin@123",
            "display_name": "Sub Admin",
            "department": "HR",
            "permissions": ["users.view", "users.edit", "system.admins.view"],
        },
    )
    assert r_sub.status_code == 200
    sub_id = r_sub.json()["id"]

    # Create another admin
    r_other = await client.post(
        "/api/v1/auth/admins",
        headers=super_hdr,
        json={
            "username": "other_admin",
            "password": "OtherAdmin@123",
            "display_name": "Other Admin",
            "permissions": ["knowledge.view"],
        },
    )
    assert r_other.status_code == 200
    other_id = r_other.json()["id"]

    # Create employee
    r_emp = await client.post(
        "/api/v1/users",
        headers=super_hdr,
        json={
            "username": "bob_emp",
            "password": "BobEmp@1234",
            "display_name": "Bob",
            "department": "研发部",
            "monthly_token_quota": 2_000_000,
            "quota_enforce": False,
        },
    )
    assert r_emp.status_code == 201
    emp_id = r_emp.json()["id"]

    sub_auth = await login_as(client, username="sub_admin", password="SubAdmin@123")
    sub_hdr = {"Authorization": f"Bearer {sub_auth['access_token']}"}

    # Hierarchy protection: sub-admin cannot edit or force-logout super_admin or other_admin
    assert (
        await client.put(
            f"/api/v1/users/{super_id}", headers=sub_hdr, json={"department": "Hacked"}
        )
    ).status_code == 403
    assert (
        await client.put(
            f"/api/v1/users/{other_id}", headers=sub_hdr, json={"department": "Hacked"}
        )
    ).status_code == 403
    assert (
        await client.post(f"/api/v1/users/{other_id}/force-logout", headers=sub_hdr)
    ).status_code == 403
    # Cannot deactivate or force-logout self
    assert (
        await client.put(f"/api/v1/users/{sub_id}", headers=sub_hdr, json={"is_active": False})
    ).status_code == 400
    assert (
        await client.post(f"/api/v1/users/{sub_id}/force-logout", headers=sub_hdr)
    ).status_code == 400

    # Batch update skips other_admin & super_admin for sub_admin, updates employee
    bu_resp = await client.post(
        "/api/v1/users/batch-update",
        headers=sub_hdr,
        json={
            "user_ids": [super_id, other_id, emp_id],
            "department": "创新中心",
            "monthly_token_quota": 500_000,
            "quota_enforce": True,
        },
    )
    assert bu_resp.status_code == 200
    assert bu_resp.json()["updated"] == 1

    # Clear quota via batch-update
    clear_resp = await client.post(
        "/api/v1/users/batch-update",
        headers=super_hdr,
        json={"user_ids": [emp_id], "clear_monthly_token_quota": True},
    )
    assert clear_resp.status_code == 200
    assert clear_resp.json()["updated"] == 1

    users_list = (await client.get("/api/v1/users", headers=super_hdr)).json()
    bob = next(u for u in users_list if u["id"] == emp_id)
    assert bob["department"] == "创新中心"
    assert bob["monthly_token_quota"] is None
    assert bob["quota_enforce"] is False

    # Force logout employee invalidates active session
    emp_auth = await login_as(client, username="bob_emp", password="BobEmp@1234")
    emp_hdr = {"Authorization": f"Bearer {emp_auth['access_token']}"}
    assert (await client.get("/api/v1/auth/me", headers=emp_hdr)).status_code == 200

    fl_resp = await client.post(f"/api/v1/users/{emp_id}/force-logout", headers=sub_hdr)
    assert fl_resp.status_code == 200
    me_after = await client.get("/api/v1/auth/me", headers=emp_hdr)
    assert me_after.status_code == 401
    assert me_after.json()["code"] == "SESSION_REVOKED"

    # Demoting admin -> employee clears permissions
    demote_resp = await client.put(
        f"/api/v1/users/{other_id}", headers=super_hdr, json={"role": "employee"}
    )
    assert demote_resp.status_code == 200
    demoted = demote_resp.json()
    assert demoted["role"] == "employee"
    assert demoted["permissions"] == []


async def test_user_kb_acl_and_quota_enforcement(client: AsyncClient, db_session) -> None:
    from app.models.audit import LlmUsageLog
    from app.models.knowledge import KBMember, KnowledgeBase

    super_auth = await login_as(client)
    super_hdr = {"Authorization": f"Bearer {super_auth['access_token']}"}
    super_id = super_auth["user"]["id"]

    # Create employee with quota 10000 (soft warning first)
    emp_resp = await client.post(
        "/api/v1/users",
        headers=super_hdr,
        json={
            "username": "quota_user",
            "password": "QuotaUser@123",
            "display_name": "Quota User",
            "monthly_token_quota": 10_000,
            "quota_enforce": False,
        },
    )
    assert emp_resp.status_code == 201
    emp_id = emp_resp.json()["id"]

    # Add restricted KB membership
    restricted_kb = KnowledgeBase(
        id="kb-restricted-test",
        name="法务受限库",
        description="仅授权成员可访问",
        visibility="restricted",
        created_by=super_id,
    )
    db_session.add(restricted_kb)
    await db_session.flush()
    db_session.add(KBMember(kb_id=restricted_kb.id, user_id=emp_id, role="editor"))
    # Insert usage logs exceeding 10,000 for both employee and super_admin
    db_session.add(
        LlmUsageLog(
            user_id=emp_id,
            username="quota_user",
            mode="rag",
            provider="openai",
            model="gpt-4o-mini",
            total_tokens=15_000,
            status="ok",
        )
    )
    db_session.add(
        LlmUsageLog(
            user_id=super_id,
            username="admin",
            mode="rag",
            provider="openai",
            model="gpt-4o-mini",
            total_tokens=15_000,
            status="ok",
        )
    )
    await db_session.commit()

    # Check KB ACL endpoint returns restricted membership + public default KB
    kb_resp = await client.get(f"/api/v1/users/{emp_id}/knowledge-bases", headers=super_hdr)
    assert kb_resp.status_code == 200
    kbs = kb_resp.json()
    assert any(k["kb_id"] == "kb-restricted-test" and k["role"] == "editor" for k in kbs)
    assert any(k["role"] == "public" for k in kbs)

    # Soft warning (quota_enforce=False) does NOT block chat
    emp_auth = await login_as(client, username="quota_user", password="QuotaUser@123")
    emp_hdr = {"Authorization": f"Bearer {emp_auth['access_token']}"}
    soft_chat = await client.post(
        "/api/v1/chat/simple", headers=emp_hdr, json={"message": "hello", "mode": "rag"}
    )
    assert soft_chat.status_code != 429

    # Hard enforce (quota_enforce=True) blocks chat with 429 QUOTA_EXCEEDED
    upd_emp = await client.put(
        f"/api/v1/users/{emp_id}", headers=super_hdr, json={"quota_enforce": True}
    )
    assert upd_emp.status_code == 200
    assert upd_emp.json()["tokens_30d"] >= 15_000

    hard_chat = await client.post(
        "/api/v1/chat/simple", headers=emp_hdr, json={"message": "hello again", "mode": "rag"}
    )
    assert hard_chat.status_code == 429
    assert hard_chat.json()["code"] == "QUOTA_EXCEEDED"

    # Super admin is exempt from personal quota hard enforcement
    await client.put(
        f"/api/v1/users/{super_id}",
        headers=super_hdr,
        json={"monthly_token_quota": 10_000, "quota_enforce": True},
    )
    super_chat = await client.post(
        "/api/v1/chat/simple", headers=super_hdr, json={"message": "admin hello", "mode": "rag"}
    )
    assert super_chat.status_code != 429


async def test_users_module_regression_guards(client: AsyncClient, db_session) -> None:
    from sqlalchemy import select

    from app.models.audit import AuditLog
    from app.models.chat import Conversation, ConversationSummary, MemoryFact
    from app.models.knowledge import KnowledgeBase

    super_auth = await login_as(client)
    super_hdr = {"Authorization": f"Bearer {super_auth['access_token']}"}
    super_id = super_auth["user"]["id"]

    # Create a sub-admin with users.view + users.view_data (no users.import!)
    sub_resp = await client.post(
        "/api/v1/auth/admins",
        headers=super_hdr,
        json={
            "username": "view_data_admin",
            "password": "ViewData@123",
            "display_name": "View Data Admin",
            "permissions": ["users.view", "users.view_data"],
        },
    )
    assert sub_resp.status_code == 200
    sub_auth = await login_as(client, username="view_data_admin", password="ViewData@123")
    sub_hdr = {"Authorization": f"Bearer {sub_auth['access_token']}"}

    # check-employee-ids is allowed for users.view (not only users.import)
    chk = await client.post(
        "/api/v1/users/check-employee-ids",
        headers=sub_hdr,
        json={"employee_ids": ["ADM-000001", "EMP-999999"]},
    )
    assert chk.status_code == 200
    assert any(item["employee_id"] == "ADM-000001" and item["registered"] for item in chk.json())

    # Self-delete returns 400
    assert (await client.delete(f"/api/v1/users/{super_id}", headers=super_hdr)).status_code == 400

    # batch-delete skips super_admin and does NOT kick super_admin's session
    emp_resp = await client.post(
        "/api/v1/users",
        headers=super_hdr,
        json={"username": "to_del_emp", "password": "ToDelEmp@123", "display_name": "To Del"},
    )
    assert emp_resp.status_code == 201
    emp_id = emp_resp.json()["id"]
    bd = await client.post(
        "/api/v1/users/batch-delete",
        headers=super_hdr,
        json={"user_ids": [super_id, emp_id]},
    )
    assert bd.status_code == 200
    assert bd.json()["deleted"] == 1
    assert (await client.get("/api/v1/auth/me", headers=super_hdr)).status_code == 200

    # batch-import skips blank rows, isolates failing-row rollback, and parses K/M quotas
    bi = await client.post(
        "/api/v1/users/batch-import",
        headers=super_hdr,
        json={
            "default_password": "Import@1234",
            "users": [
                {"username": "  ", "display_name": "", "employee_id": ""},
                {
                    "employee_id": "ADM-000001",
                    "username": "dup_adm",
                    "display_name": "Dup",
                    "monthly_token_quota": "500K",
                },
                {
                    "employee_id": "EMP-005001",
                    "username": "imp_k_user",
                    "display_name": "Imp K",
                    "monthly_token_quota": "500K",
                },
                {
                    "employee_id": "EMP-005002",
                    "username": "imp_m_user",
                    "display_name": "Imp M",
                    "monthly_token_quota": "1.5M",
                },
            ],
        },
    )
    assert bi.status_code == 200
    bi_json = bi.json()
    assert bi_json["total"] == 3
    assert bi_json["created"] == 2
    assert bi_json["failed"] == 1

    users_list = (await client.get("/api/v1/users", headers=super_hdr)).json()
    u_k = next(u for u in users_list if u["username"] == "imp_k_user")
    u_m = next(u for u in users_list if u["username"] == "imp_m_user")
    assert u_k["monthly_token_quota"] == 500_000
    assert u_m["monthly_token_quota"] == 1_500_000

    # PUT /users/{id} audit records boolean False updates in detail.fields
    upd = await client.put(
        f"/api/v1/users/{u_k['id']}",
        headers=super_hdr,
        json={"is_active": False, "quota_enforce": False},
    )
    assert upd.status_code == 200
    audit_row = (
        (
            await db_session.execute(
                select(AuditLog)
                .where(AuditLog.action == "user.update", AuditLog.resource_id == u_k["id"])
                .order_by(AuditLog.id.desc())
            )
        )
        .scalars()
        .first()
    )
    assert audit_row is not None
    assert "is_active" in audit_row.detail["fields"]
    assert "quota_enforce" in audit_row.detail["fields"]

    # super_admin KB ACL includes restricted KBs with role='super_admin'
    rkb = KnowledgeBase(
        id="kb-super-acl-reg",
        name="高管机密库",
        description="受限测试",
        visibility="restricted",
        created_by=super_id,
    )
    db_session.add(rkb)
    await db_session.commit()
    kb_resp = await client.get(f"/api/v1/users/{super_id}/knowledge-bases", headers=super_hdr)
    assert kb_resp.status_code == 200
    assert any(k["kb_id"] == "kb-super-acl-reg" and k["role"] == "super_admin" for k in kb_resp.json())

    # Seed fact and summary for u_k
    conv = Conversation(id="conv-reg-1", user_id=u_k["id"], title="Reg Conv", mode="rag")
    db_session.add(conv)
    await db_session.flush()
    fact = MemoryFact(user_id=u_k["id"], content="原始记忆事实", normalized_hash="h-reg-1")
    summary = ConversationSummary(user_id=u_k["id"], conversation_id=conv.id, summary="原始摘要")
    db_session.add_all([fact, summary])
    await db_session.commit()

    # Empty ids=[] bulk-delete is a no-op
    assert (
        await client.post(
            f"/api/v1/users/{u_k['id']}/facts/bulk-delete", headers=super_hdr, json={"ids": []}
        )
    ).status_code == 200
    assert (
        await client.post(
            f"/api/v1/users/{u_k['id']}/summaries/bulk-delete", headers=super_hdr, json={"ids": []}
        )
    ).status_code == 200
    assert (
        await client.get(f"/api/v1/users/{u_k['id']}/facts", headers=super_hdr)
    ).json()["total"] == 1
    assert (
        await client.get(f"/api/v1/users/{u_k['id']}/summaries", headers=super_hdr)
    ).json()["total"] == 1

    # Whitespace-only fact/summary edits return 400
    assert (
        await client.put(
            f"/api/v1/users/{u_k['id']}/facts/{fact.id}",
            headers=super_hdr,
            json={"content": "   "},
        )
    ).status_code == 400
    assert (
        await client.put(
            f"/api/v1/users/{u_k['id']}/summaries/{summary.id}",
            headers=super_hdr,
            json={"summary": "   "},
        )
    ).status_code == 400

    # Sub-admin with users.view_data gets 403 mutating super_admin data
    assert (
        await client.post(f"/api/v1/users/{super_id}/clear-data", headers=sub_hdr)
    ).status_code == 403
    assert (
        await client.delete(f"/api/v1/users/{super_id}/facts/{fact.id}", headers=sub_hdr)
    ).status_code == 403


async def test_personal_session_management_and_logout_revocation(client: AsyncClient) -> None:
    admin_auth = await login_as(client)
    hdr = {"Authorization": f"Bearer {admin_auth['access_token']}"}

    # Create employee and perform two logins (second forced so we have 2 session rows)
    create_resp = await client.post(
        "/api/v1/users",
        headers=hdr,
        json={"username": "sess_user", "password": "Emp@123456", "display_name": "会话测试"},
    )
    assert create_resp.status_code in (200, 201)

    first_login = await client.post(
        "/api/v1/auth/login",
        json={"username": "sess_user", "password": "Emp@123456"},
        headers={"User-Agent": "Mozilla/5.0 Chrome/129.0 Windows"},
    )
    assert first_login.status_code == 200

    second_login = await client.post(
        "/api/v1/auth/force-login",
        json={"username": "sess_user", "password": "Emp@123456"},
        headers={"User-Agent": "Mozilla/5.0 Safari/18.0 Macintosh"},
    )
    assert second_login.status_code == 200
    tok2 = second_login.json()["access_token"]
    hdr2 = {"Authorization": f"Bearer {tok2}"}

    sess_resp = await client.get("/api/v1/auth/sessions", headers=hdr2)
    assert sess_resp.status_code == 200
    sessions = sess_resp.json()
    assert len(sessions) >= 2
    assert sum(1 for s in sessions if s["is_current"]) == 1
    current_sess = next(s for s in sessions if s["is_current"])

    # Revoke other sessions -> keeps current active
    revoke_others = await client.post("/api/v1/auth/sessions/revoke-others", headers=hdr2)
    assert revoke_others.status_code == 200
    assert revoke_others.json()["revoked_count"] >= 1

    still_ok = await client.get("/api/v1/auth/me", headers=hdr2)
    assert still_ok.status_code == 200

    # Revoking current session invalidates token immediately (401 SESSION_REVOKED)
    del_cur = await client.delete(f"/api/v1/auth/sessions/{current_sess['id']}", headers=hdr2)
    assert del_cur.status_code == 200
    assert del_cur.json()["revoked_active"] is True

    revoked_me = await client.get("/api/v1/auth/me", headers=hdr2)
    assert revoked_me.status_code == 401
    assert revoked_me.json()["code"] == "SESSION_REVOKED"

    # Re-login and logout -> marks session row as revoked
    third_login = await client.post(
        "/api/v1/auth/login",
        json={"username": "sess_user", "password": "Emp@123456"},
    )
    assert third_login.status_code == 200
    tok3 = third_login.json()["access_token"]
    hdr3 = {"Authorization": f"Bearer {tok3}"}
    assert (await client.post("/api/v1/auth/logout", headers=hdr3)).status_code == 200

    fourth_login = await client.post(
        "/api/v1/auth/login",
        json={"username": "sess_user", "password": "Emp@123456"},
    )
    assert fourth_login.status_code == 200
    hdr4 = {"Authorization": f"Bearer {fourth_login.json()['access_token']}"}
    after_logout_sessions = (await client.get("/api/v1/auth/sessions", headers=hdr4)).json()
    assert sum(1 for s in after_logout_sessions if s["is_revoked"]) >= 2


async def test_per_workspace_sso_conflict_policy(client: AsyncClient) -> None:
    admin_auth = await login_as(client)
    hdr = {"Authorization": f"Bearer {admin_auth['access_token']}"}

    ws_resp = await client.post(
        "/api/v1/workspaces",
        headers=hdr,
        json={
            "name": "免互斥测试空间",
            "slug": "no-sso-conflict",
            "sso_conflict_enabled": False,
        },
    )
    assert ws_resp.status_code == 200
    ws_id = ws_resp.json()["id"]

    await client.post(
        "/api/v1/users",
        headers=hdr,
        json={"username": "sso_ws_emp", "password": "Emp@123456", "display_name": "SSO 测试"},
    )
    login1 = await client.post(
        "/api/v1/auth/login",
        json={"username": "sso_ws_emp", "password": "Emp@123456"},
    )
    assert login1.status_code == 200
    emp_hdr = {"Authorization": f"Bearer {login1.json()['access_token']}"}

    # Default workspace has sso_conflict_enabled=True -> 409 conflict
    conflict = await client.post(
        "/api/v1/auth/login",
        json={"username": "sso_ws_emp", "password": "Emp@123456"},
    )
    assert conflict.status_code == 409

    # Switch employee's active workspace to one with sso_conflict_enabled=False -> allowed without 409
    sw = await client.post(
        "/api/v1/workspaces/active",
        headers=emp_hdr,
        json={"workspace_id": ws_id},
    )
    assert sw.status_code == 200

    login2 = await client.post(
        "/api/v1/auth/login",
        json={"username": "sso_ws_emp", "password": "Emp@123456"},
    )
    assert login2.status_code == 200


async def test_public_login_config(client: AsyncClient) -> None:
    resp = await client.get("/api/v1/auth/public-config")
    assert resp.status_code == 200
    data = resp.json()
    assert data["app_name"]
    assert data["app_version"]
    assert data["workspace_name"] == "默认企业空间"
    assert isinstance(data["sso_conflict_enabled"], bool)
    assert data["supported_identifiers"] == ["username", "employee_id", "email"]
    assert data["login_max_attempts"] == 5
    assert data["login_lockout_seconds"] == 300


async def test_email_login_unique_and_duplicate_rejection(client: AsyncClient) -> None:
    admin_auth = await login_as(client)
    hdr = {"Authorization": f"Bearer {admin_auth['access_token']}"}

    r1 = await client.post(
        "/api/v1/users",
        headers=hdr,
        json={
            "username": "email_u1",
            "password": "EmailPass@123",
            "display_name": "邮箱用户1",
            "email": "Alice.Zhang@Corp.com",
        },
    )
    assert r1.status_code == 201

    # Case-insensitive unique email login succeeds
    ok = await client.post(
        "/api/v1/auth/login",
        json={"username": "alice.zhang@corp.com", "password": "EmailPass@123"},
    )
    assert ok.status_code == 200
    assert ok.json()["user"]["username"] == "email_u1"

    # Second user sharing same email disables ambiguous email login
    r2 = await client.post(
        "/api/v1/users",
        headers=hdr,
        json={
            "username": "email_u2",
            "password": "EmailPass@123",
            "display_name": "邮箱用户2",
            "email": "alice.zhang@corp.com",
        },
    )
    assert r2.status_code == 201

    dup = await client.post(
        "/api/v1/auth/login",
        json={"username": "alice.zhang@corp.com", "password": "EmailPass@123"},
    )
    assert dup.status_code == 401
    assert dup.json()["code"] == "INVALID_CREDENTIALS"


async def test_login_lockout_audit_and_reset_on_success(client: AsyncClient) -> None:
    admin_auth = await login_as(client)
    hdr = {"Authorization": f"Bearer {admin_auth['access_token']}"}
    await client.post(
        "/api/v1/users",
        headers=hdr,
        json={
            "username": "lock_user",
            "password": "LockPass@123",
            "display_name": "锁定测试",
        },
    )

    # First 4 failures return remaining_attempts
    for idx in range(4):
        r = await client.post(
            "/api/v1/auth/login",
            json={"username": "lock_user", "password": "WrongPassword!1"},
        )
        assert r.status_code == 401
        body = r.json()
        assert body["code"] == "INVALID_CREDENTIALS"
        assert body["meta"]["remaining_attempts"] == 4 - idx

    # 5th failure locks account
    r5 = await client.post(
        "/api/v1/auth/login",
        json={"username": "lock_user", "password": "WrongPassword!1"},
    )
    assert r5.status_code == 429
    assert r5.json()["code"] == "LOGIN_LOCKED"
    assert int(r5.headers["retry-after"]) > 0
    assert r5.json()["meta"]["retry_after_seconds"] > 0

    # Even valid password is blocked while locked
    r_blocked = await client.post(
        "/api/v1/auth/login",
        json={"username": "lock_user", "password": "LockPass@123"},
    )
    assert r_blocked.status_code == 429
    assert r_blocked.json()["code"] == "LOGIN_LOCKED"

    # Audit logs recorded without plaintext password
    logs = await client.get("/api/v1/audit/logs?limit=20", headers=hdr)
    assert logs.status_code == 200
    items = logs.json()["items"]
    actions = [item["action"] for item in items]
    assert "auth.login_failed" in actions
    assert "auth.login_locked" in actions
    assert "WrongPassword!1" not in str(items)

    # Successful login for another user resets failure counters
    await client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "WrongPassword!2"},
    )
    ok_admin = await client.post(
        "/api/v1/auth/force-login",
        json={"username": "admin", "password": "Admin@123"},
    )
    assert ok_admin.status_code == 200
    admin_hdr = {"Authorization": f"Bearer {ok_admin.json()['access_token']}"}
    sec_logs = await client.get(
        "/api/v1/auth/profile/security-logs?action=auth.login", headers=admin_hdr
    )
    assert sec_logs.status_code == 200
    sec_actions = [item["action"] for item in sec_logs.json()]
    assert "auth.login_failed" in sec_actions
    assert "auth.force_login" in sec_actions


async def test_disabled_user_and_conflict_session_summary(client: AsyncClient) -> None:
    admin_auth = await login_as(client)
    hdr = {"Authorization": f"Bearer {admin_auth['access_token']}"}
    created = await client.post(
        "/api/v1/users",
        headers=hdr,
        json={
            "username": "summary_user",
            "password": "SumPass@1234",
            "display_name": "摘要测试",
        },
    )
    assert created.status_code == 201
    uid = created.json()["id"]

    # First login with explicit User-Agent and X-Forwarded-For
    first = await client.post(
        "/api/v1/auth/login",
        json={"username": "summary_user", "password": "SumPass@1234"},
        headers={
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X) Chrome/130.0.0.0 Safari/537.36",
            "X-Forwarded-For": "203.0.113.42",
        },
    )
    assert first.status_code == 200

    # Second login triggers 409 with masked active_session summary
    conflict = await client.post(
        "/api/v1/auth/login",
        json={"username": "summary_user", "password": "SumPass@1234"},
    )
    assert conflict.status_code == 409
    c_body = conflict.json()
    assert c_body["code"] == "SESSION_CONFLICT"
    active_sess = c_body["meta"]["active_session"]
    assert active_sess["device_label"] == "Chrome · macOS"
    assert active_sess["ip_masked"] == "203.0.*.*"
    assert active_sess["logged_in_at"]

    # Disable user -> wrong password still yields INVALID_CREDENTIALS, valid password yields ACCOUNT_DISABLED
    upd = await client.put(f"/api/v1/users/{uid}", headers=hdr, json={"is_active": False})
    assert upd.status_code == 200

    wrong_pw = await client.post(
        "/api/v1/auth/login",
        json={"username": "summary_user", "password": "Wrong@12345"},
    )
    assert wrong_pw.status_code == 401
    assert wrong_pw.json()["code"] == "INVALID_CREDENTIALS"

    right_pw = await client.post(
        "/api/v1/auth/login",
        json={"username": "summary_user", "password": "SumPass@1234"},
    )
    assert right_pw.status_code == 401
    assert right_pw.json()["code"] == "ACCOUNT_DISABLED"


async def test_login_ip_rate_limit(client: AsyncClient, monkeypatch) -> None:
    from app.core.config import settings

    monkeypatch.setattr(settings, "login_ip_rate_limit_per_min", 3)
    for _ in range(3):
        r = await client.post(
            "/api/v1/auth/login",
            json={"username": "nobody_rl", "password": "WrongPass@123"},
        )
        assert r.status_code == 401

    blocked = await client.post(
        "/api/v1/auth/login",
        json={"username": "nobody_rl", "password": "WrongPass@123"},
    )
    assert blocked.status_code == 429
    assert blocked.json()["code"] == "RATE_LIMITED"
    assert int(blocked.headers["retry-after"]) > 0


