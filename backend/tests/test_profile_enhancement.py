"""Tests for Personal Center profile enhancement, security hardening, and AI personalization."""

from __future__ import annotations

import json
from pathlib import Path

from httpx import AsyncClient

from app.agent.graph import _build_system_prompt
from app.core.config import settings
from tests.conftest import login_as

# Minimal valid 1x1 PNG bytes
VALID_PNG = (
    b"\x89PNG\r\n\x1a\n"
    b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15c4"
    b"\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4"
    b"\x00\x00\x00\x00IEND\xaeB`\x82"
)


async def _create_employee(
    client: AsyncClient,
    admin_hdr: dict[str, str],
    username: str,
    password: str,
    department: str = "研发部",
) -> dict:
    resp = await client.post(
        "/api/v1/users",
        headers=admin_hdr,
        json={
            "username": username,
            "password": password,
            "display_name": username.title(),
            "department": department,
            "role": "employee",
            "monthly_token_quota": 500_000,
            "quota_enforce": False,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


async def test_profile_fields_validation_and_department_acl_protection(
    client: AsyncClient,
) -> None:
    admin_auth = await login_as(client)
    admin_hdr = {"Authorization": f"Bearer {admin_auth['access_token']}"}

    # Create a department-restricted knowledge base for 财务部
    kb_resp = await client.post(
        "/api/v1/knowledge/bases",
        headers=admin_hdr,
        json={
            "name": "财务核心机密库",
            "visibility": "department",
            "allowed_departments": ["财务部"],
        },
    )
    assert kb_resp.status_code in (200, 201), kb_resp.text
    secret_kb_id = kb_resp.json()["id"]

    await _create_employee(client, admin_hdr, "emp_sec", "EmpSec@1234", department="研发部")
    emp_auth = await login_as(client, username="emp_sec", password="EmpSec@1234")
    emp_hdr = {"Authorization": f"Bearer {emp_auth['access_token']}"}

    # Invalid email and phone rejected
    bad_email = await client.put(
        "/api/v1/auth/profile", headers=emp_hdr, json={"email": "not-an-email"}
    )
    assert bad_email.status_code == 400
    bad_phone = await client.put(
        "/api/v1/auth/profile", headers=emp_hdr, json={"phone": "abc!!!"}
    )
    assert bad_phone.status_code == 400

    # Valid update + attempt to tamper department (must be ignored!)
    upd = await client.put(
        "/api/v1/auth/profile",
        headers=emp_hdr,
        json={
            "display_name": "安全测试员",
            "email": "emp_sec@company.com",
            "title": "安全工程师",
            "phone": "+86 138-0000-1234",
            "bio": "负责应用安全与权限审计",
            "department": "财务部",
        },
    )
    assert upd.status_code == 200, upd.text
    data = upd.json()
    assert data["display_name"] == "安全测试员"
    assert data["email"] == "emp_sec@company.com"
    assert data["title"] == "安全工程师"
    assert data["phone"] == "+86 138-0000-1234"
    assert data["bio"] == "负责应用安全与权限审计"
    # Department must remain unchanged
    assert data["department"] == "研发部"

    # Must NOT have gained access to 财务部 KB
    ov = await client.get("/api/v1/auth/profile/overview", headers=emp_hdr)
    assert ov.status_code == 200, ov.text
    kb_ids = [kb["kb_id"] for kb in ov.json()["knowledge_bases"]]
    assert secret_kb_id not in kb_ids


async def test_password_change_requires_current_password_and_revokes_other_sessions(
    client: AsyncClient,
) -> None:
    admin_auth = await login_as(client)
    admin_hdr = {"Authorization": f"Bearer {admin_auth['access_token']}"}
    await _create_employee(client, admin_hdr, "emp_pwd", "OldPass@1234")

    # Login twice via force-login so there is a replaced/active prior session
    s1 = await login_as(client, username="emp_pwd", password="OldPass@1234")
    r_force = await client.post(
        "/api/v1/auth/force-login",
        json={"username": "emp_pwd", "password": "OldPass@1234"},
    )
    assert r_force.status_code == 200
    hdr = {"Authorization": f"Bearer {r_force.json()['access_token']}"}
    assert s1["access_token"]

    # Attempt via legacy PUT /auth/profile without current_password -> 400
    no_cur = await client.put(
        "/api/v1/auth/profile", headers=hdr, json={"password": "NewPass@5678"}
    )
    assert no_cur.status_code == 400

    # Wrong current_password -> 400
    wrong_cur = await client.post(
        "/api/v1/auth/password",
        headers=hdr,
        json={"current_password": "Wrong@1234", "new_password": "NewPass@5678"},
    )
    assert wrong_cur.status_code == 400

    # Same password rejected -> 400
    same_pw = await client.post(
        "/api/v1/auth/password",
        headers=hdr,
        json={"current_password": "OldPass@1234", "new_password": "OldPass@1234"},
    )
    assert same_pw.status_code == 400

    # Valid change succeeds, records password_updated_at, and revokes other sessions
    ok = await client.post(
        "/api/v1/auth/password",
        headers=hdr,
        json={
            "current_password": "OldPass@1234",
            "new_password": "NewPass@5678",
            "revoke_other_sessions": True,
        },
    )
    assert ok.status_code == 200, ok.text
    res = ok.json()
    assert res["password_updated_at"]
    assert res["revoked_other_sessions"] >= 1

    me = await client.get("/api/v1/auth/me", headers=hdr)
    assert me.status_code == 200
    assert me.json()["password_updated_at"] is not None

    # Old password no longer works
    old_login = await client.post(
        "/api/v1/auth/force-login",
        json={"username": "emp_pwd", "password": "OldPass@1234"},
    )
    assert old_login.status_code == 401


async def test_avatar_magic_bytes_validation_and_old_file_cleanup(
    client: AsyncClient,
) -> None:
    admin_auth = await login_as(client)
    hdr = {"Authorization": f"Bearer {admin_auth['access_token']}"}

    # Fake PNG containing plain text must be rejected
    fake_resp = await client.post(
        "/api/v1/auth/avatar",
        headers=hdr,
        files={"file": ("fake.png", b"not actually a png", "image/png")},
    )
    assert fake_resp.status_code == 400

    # First valid PNG upload
    up1 = await client.post(
        "/api/v1/auth/avatar",
        headers=hdr,
        files={"file": ("a1.png", VALID_PNG, "image/png")},
    )
    assert up1.status_code == 200, up1.text
    url1 = up1.json()["url"]
    key1 = url1.rsplit("/", 1)[-1]
    path1 = Path(settings.avatar_dir) / key1
    assert path1.is_file()

    # Second upload should remove the first file
    up2 = await client.post(
        "/api/v1/auth/avatar",
        headers=hdr,
        files={"file": ("a2.png", VALID_PNG, "image/png")},
    )
    assert up2.status_code == 200, up2.text
    url2 = up2.json()["url"]
    key2 = url2.rsplit("/", 1)[-1]
    path2 = Path(settings.avatar_dir) / key2
    assert path2.is_file()
    assert not path1.exists()

    # DELETE /auth/avatar removes the file and clears avatar_url
    del_resp = await client.delete("/api/v1/auth/avatar", headers=hdr)
    assert del_resp.status_code == 200, del_resp.text
    assert del_resp.json()["avatar_url"] == ""
    assert not path2.exists()


async def test_profile_overview_usage_logs_isolation_and_export(
    client: AsyncClient,
) -> None:
    admin_auth = await login_as(client)
    admin_hdr = {"Authorization": f"Bearer {admin_auth['access_token']}"}
    await _create_employee(client, admin_hdr, "emp_a", "EmpA@12345")
    await _create_employee(client, admin_hdr, "emp_b", "EmpB@12345")

    auth_a = await login_as(client, username="emp_a", password="EmpA@12345")
    auth_b = await login_as(client, username="emp_b", password="EmpB@12345")
    hdr_a = {"Authorization": f"Bearer {auth_a['access_token']}"}
    hdr_b = {"Authorization": f"Bearer {auth_b['access_token']}"}

    # Add memories for A and B
    await client.post("/api/v1/chat/memories", headers=hdr_a, json={"content": "用户A专属记忆"})
    await client.post("/api/v1/chat/memories", headers=hdr_b, json={"content": "用户B专属记忆"})

    # Trigger offline chat for A to record usage
    chat_a = await client.post(
        "/api/v1/chat/simple",
        headers=hdr_a,
        json={"message": "请总结企业规范", "mode": "rag"},
    )
    assert chat_a.status_code == 200, chat_a.text

    # Overview for A
    ov_a = await client.get("/api/v1/auth/profile/overview", headers=hdr_a)
    assert ov_a.status_code == 200, ov_a.text
    body_a = ov_a.json()
    assert body_a["user"]["username"] == "emp_a"
    assert body_a["security"]["using_default_password"] is False
    assert "personal" in body_a["quota"]
    assert "department" in body_a["quota"]
    assert "workspace" in body_a["quota"]
    assert body_a["assets"]["fact_count"] == 1
    assert body_a["assets"]["conversation_count"] >= 1

    # Usage isolation: A has usage, B has 0
    usage_a = (await client.get("/api/v1/auth/profile/usage?days=7", headers=hdr_a)).json()
    usage_b = (await client.get("/api/v1/auth/profile/usage?days=7", headers=hdr_b)).json()
    assert usage_a["summary"]["requests"] >= 1
    assert len(usage_a["daily"]) == 7
    assert usage_b["summary"]["requests"] == 0

    # Security logs strictly isolated
    logs_a = (await client.get("/api/v1/auth/profile/security-logs", headers=hdr_a)).json()
    assert logs_a
    assert all(item["username"] == "emp_a" for item in logs_a)

    # Export JSON contains only A's data and no password_hash
    exp = await client.post("/api/v1/auth/profile/export", headers=hdr_a)
    assert exp.status_code == 200
    assert "attachment;" in exp.headers.get("content-disposition", "")
    exported = json.loads(exp.content.decode("utf-8"))
    assert exported["user"]["username"] == "emp_a"
    assert "password_hash" not in exported["user"]
    assert [m["content"] for m in exported["memories"]] == ["用户A专属记忆"]

    # Clear all memories for A only
    clr = await client.delete("/api/v1/chat/memories", headers=hdr_a)
    assert clr.status_code == 200
    assert clr.json()["deleted_count"] == 1

    mems_a = (await client.get("/api/v1/chat/memories", headers=hdr_a)).json()
    mems_b = (await client.get("/api/v1/chat/memories", headers=hdr_b)).json()
    assert mems_a["total"] == 0
    assert mems_b["total"] == 1


async def test_ai_personalization_preferences_and_prompt_injection(client: AsyncClient) -> None:
    admin_auth = await login_as(client)
    hdr = {"Authorization": f"Bearer {admin_auth['access_token']}"}

    # Invalid enum values are ignored while valid values are normalized and saved
    put_resp = await client.put(
        "/api/v1/auth/preferences",
        headers=hdr,
        json={
            "preferences": {
                "ai_reply_style": "concise",
                "ai_reply_language": "zh-CN",
                "ai_custom_instructions": "  优先列出关键 SQL 与检查项。  ",
                "memory_auto_extract": False,
                "default_model": "gpt-4.1-mini",
                "theme_mode": "invalid-theme",
            }
        },
    )
    assert put_resp.status_code == 200, put_resp.text
    prefs = put_resp.json()["preferences"]
    assert prefs["ai_reply_style"] == "concise"
    assert prefs["ai_reply_language"] == "zh-CN"
    assert prefs["ai_custom_instructions"] == "优先列出关键 SQL 与检查项。"
    assert prefs["memory_auto_extract"] is False
    assert prefs["default_model"] == "gpt-4.1-mini"
    assert "theme_mode" not in prefs

    from app.services.profile_service import build_personalization_prompt

    prompt_block = build_personalization_prompt(prefs)
    assert "简洁扼要" in prompt_block
    assert "简体中文" in prompt_block
    assert "优先列出关键 SQL 与检查项。" in prompt_block

    built = _build_system_prompt(
        {"system_prompt": "系统基座提示词", "user_personalization_prompt": prompt_block},
        "",
    )
    assert "系统基座提示词" in built
    assert "【用户个性化回复偏好" in built
    assert "优先列出关键 SQL 与检查项。" in built

    # Admin overview detects default initial password
    ov = (await client.get("/api/v1/auth/profile/overview", headers=hdr)).json()
    assert ov["security"]["using_default_password"] is True
    assert ov["security"]["security_score"] <= 45
