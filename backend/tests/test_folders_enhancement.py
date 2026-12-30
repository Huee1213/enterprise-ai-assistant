"""Comprehensive tests for Project-lite conversation folders and conversation lifecycle APIs."""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from app.agent.graph import _build_system_prompt
from app.core.api_scopes import check_api_key_scopes, resolve_route_policy
from app.core.database import AsyncSessionLocal
from app.models.chat import Artifact, Conversation, ConversationSummary, Message
from tests.conftest import login_as


async def _auth_headers(client: AsyncClient) -> dict[str, str]:
    tok = await login_as(client)
    return {"Authorization": f"Bearer {tok['access_token']}"}


@pytest.mark.asyncio
async def test_folder_crud_whitelist_clear_reorder_and_stats(client: AsyncClient) -> None:
    headers = await _auth_headers(client)

    # Create KB to verify default_kb_ids storage and inheritance
    kb_resp = await client.post(
        "/api/v1/knowledge/bases",
        json={"name": "财务制度库", "visibility": "public"},
        headers=headers,
    )
    assert kb_resp.status_code == 201, kb_resp.text
    kb_id = kb_resp.json()["id"]

    # Reject invalid icon / color / mode
    bad_icon = await client.post(
        "/api/v1/folders", json={"name": "非法图标", "icon": "unicorn"}, headers=headers
    )
    assert bad_icon.status_code == 400
    bad_color = await client.post(
        "/api/v1/folders", json={"name": "非法色标", "color": "neon"}, headers=headers
    )
    assert bad_color.status_code == 400
    bad_mode = await client.post(
        "/api/v1/folders", json={"name": "非法模式", "default_mode": "turbo"}, headers=headers
    )
    assert bad_mode.status_code == 400

    # Create two folders with Project-lite fields
    f1_resp = await client.post(
        "/api/v1/folders",
        json={
            "name": "Q3 预算评审",
            "description": "财务评审专属空间",
            "icon": "briefcase",
            "color": "emerald",
            "is_pinned": False,
            "default_mode": "rag",
            "default_kb_ids": [kb_id],
            "system_prompt": "请始终以财务审计口径作答。",
        },
        headers=headers,
    )
    assert f1_resp.status_code == 201, f1_resp.text
    f1 = f1_resp.json()
    assert f1["icon"] == "briefcase"
    assert f1["color"] == "emerald"
    assert f1["default_mode"] == "rag"
    assert f1["default_kb_ids"] == [kb_id]
    assert f1["has_instructions"] is True
    assert f1["conversation_count"] == 0

    f2_resp = await client.post(
        "/api/v1/folders",
        json={"name": "研发方案", "icon": "code", "color": "sky"},
        headers=headers,
    )
    assert f2_resp.status_code == 201
    f2 = f2_resp.json()
    assert f2["sort_order"] > f1["sort_order"]

    # Reorder folders so f2 precedes f1
    reorder_resp = await client.post(
        "/api/v1/folders/reorder",
        json={"folder_ids": [f2["id"], f1["id"]]},
        headers=headers,
    )
    assert reorder_resp.status_code == 200
    ordered_ids = [item["id"] for item in reorder_resp.json()["items"]]
    assert ordered_ids.index(f2["id"]) < ordered_ids.index(f1["id"])

    # Pin f1 -> pinned folders sort before unpinned regardless of sort_order
    pin_resp = await client.put(
        f"/api/v1/folders/{f1['id']}",
        json={"is_pinned": True, "default_mode": None},
        headers=headers,
    )
    assert pin_resp.status_code == 200
    assert pin_resp.json()["is_pinned"] is True
    # Explicit null clears default_mode via exclude_unset=True
    assert pin_resp.json()["default_mode"] is None

    listed = (await client.get("/api/v1/folders", headers=headers)).json()["items"]
    assert listed[0]["id"] == f1["id"]

    # Create active, pinned, and archived conversations inside f1 to verify aggregated stats
    c1 = (
        await client.post(
            "/api/v1/chat/conversations",
            json={"title": "预算对话1", "folder_id": f1["id"], "create_artifact": False},
            headers=headers,
        )
    ).json()
    c2 = (
        await client.post(
            "/api/v1/chat/conversations",
            json={"title": "预算对话2", "folder_id": f1["id"], "create_artifact": False},
            headers=headers,
        )
    ).json()
    await client.patch(
        f"/api/v1/chat/conversations/{c1['conversation_id']}",
        json={"is_pinned": True},
        headers=headers,
    )
    await client.patch(
        f"/api/v1/chat/conversations/{c2['conversation_id']}",
        json={"is_archived": True},
        headers=headers,
    )

    listed_after = (await client.get("/api/v1/folders", headers=headers)).json()["items"]
    f1_stats = next(item for item in listed_after if item["id"] == f1["id"])
    assert f1_stats["conversation_count"] == 1
    assert f1_stats["pinned_count"] == 1
    assert f1_stats["archived_count"] == 1
    assert f1_stats["latest_activity_at"] is not None


@pytest.mark.asyncio
async def test_conversation_default_uncategorized_and_folder_inheritance(
    client: AsyncClient,
) -> None:
    headers = await _auth_headers(client)

    kb_resp = await client.post(
        "/api/v1/knowledge/bases",
        json={"name": "研发规范库", "visibility": "public"},
        headers=headers,
    )
    assert kb_resp.status_code == 201
    kb_id = kb_resp.json()["id"]

    folder = (
        await client.post(
            "/api/v1/folders",
            json={
                "name": "架构委员会",
                "default_mode": "rag",
                "default_kb_ids": [kb_id],
                "system_prompt": "回答需包含风险评估与回滚方案。",
            },
            headers=headers,
        )
    ).json()

    # Default creation without folder_id MUST stay uncategorized (null)
    uncat = (
        await client.post(
            "/api/v1/chat/conversations",
            json={"title": "临时提问", "create_artifact": False},
            headers=headers,
        )
    ).json()
    assert uncat["folder_id"] is None
    assert uncat["mode"] == "agent"
    assert uncat["kb_ids"] == []

    # Creating inside folder with omitted mode/kb_ids inherits folder defaults
    inherited = (
        await client.post(
            "/api/v1/chat/conversations",
            json={"title": "架构评审", "folder_id": folder["id"], "create_artifact": False},
            headers=headers,
        )
    ).json()
    assert inherited["folder_id"] == folder["id"]
    assert inherited["mode"] == "rag"
    assert inherited["kb_ids"] == [kb_id]

    # Explicit overrides take precedence over folder defaults
    overridden = (
        await client.post(
            "/api/v1/chat/conversations",
            json={
                "title": "显式覆盖",
                "folder_id": folder["id"],
                "mode": "agent",
                "kb_ids": [],
                "create_artifact": False,
            },
            headers=headers,
        )
    ).json()
    assert overridden["mode"] == "agent"
    assert overridden["kb_ids"] == []

    # Prompt injection helper appends folder instructions
    prompt = _build_system_prompt(
        {
            "system_prompt": "基础助手指令",
            "folder_name": "架构委员会",
            "folder_system_prompt": "回答需包含风险评估与回滚方案。",
        },
        "",
    )
    assert "【当前对话文件夹「架构委员会」专属指令】" in prompt
    assert "风险评估与回滚方案" in prompt

    # SSE stream meta exposes folder_id & folder_instructions_applied
    stream_resp = await client.post(
        "/api/v1/chat/stream",
        json={
            "message": "评估一次数据库迁移方案",
            "conversation_id": inherited["conversation_id"],
            "mode": "rag",
        },
        headers=headers,
    )
    assert stream_resp.status_code == 200
    assert f'"folder_id": "{folder["id"]}"' in stream_resp.text
    assert '"folder_instructions_applied": true' in stream_resp.text


@pytest.mark.asyncio
async def test_folder_delete_strategies(client: AsyncClient) -> None:
    headers = await _auth_headers(client)
    me = (await client.get("/api/v1/auth/me", headers=headers)).json()

    f_src = (await client.post("/api/v1/folders", json={"name": "源组"}, headers=headers)).json()
    f_dst = (await client.post("/api/v1/folders", json={"name": "目标组"}, headers=headers)).json()
    f_del = (await client.post("/api/v1/folders", json={"name": "销毁组"}, headers=headers)).json()

    # Strategy 1: uncategorize (default)
    c_uncat = (
        await client.post(
            "/api/v1/chat/conversations",
            json={"title": "保留为未归类", "folder_id": f_src["id"], "create_artifact": False},
            headers=headers,
        )
    ).json()
    res_uncat = await client.delete(
        f"/api/v1/folders/{f_src['id']}?mode=uncategorize", headers=headers
    )
    assert res_uncat.status_code == 200
    assert res_uncat.json()["affected_conversations"] == 1
    c_uncat_after = (
        await client.get(f"/api/v1/chat/conversations/{c_uncat['conversation_id']}", headers=headers)
    ).json()
    assert c_uncat_after["folder_id"] is None

    # Strategy 2: move_to_folder + reject invalid target (self)
    f_move = (await client.post("/api/v1/folders", json={"name": "迁移源"}, headers=headers)).json()
    bad_self = await client.delete(
        f"/api/v1/folders/{f_move['id']}?mode=move_to_folder&target_folder_id={f_move['id']}",
        headers=headers,
    )
    assert bad_self.status_code == 400
    missing_target = await client.delete(
        f"/api/v1/folders/{f_move['id']}?mode=move_to_folder", headers=headers
    )
    assert missing_target.status_code == 400

    c_move = (
        await client.post(
            "/api/v1/chat/conversations",
            json={"title": "将被迁移", "folder_id": f_move["id"], "create_artifact": False},
            headers=headers,
        )
    ).json()
    res_move = await client.delete(
        f"/api/v1/folders/{f_move['id']}?mode=move_to_folder&target_folder_id={f_dst['id']}",
        headers=headers,
    )
    assert res_move.status_code == 200
    assert res_move.json()["target_folder_id"] == f_dst["id"]
    c_move_after = (
        await client.get(f"/api/v1/chat/conversations/{c_move['conversation_id']}", headers=headers)
    ).json()
    assert c_move_after["folder_id"] == f_dst["id"]

    # Strategy 3: delete_conversations preserves saved Artifact with conversation_id=None
    c_del = (
        await client.post(
            "/api/v1/chat/conversations",
            json={"title": "连同删除", "folder_id": f_del["id"], "create_artifact": True},
            headers=headers,
        )
    ).json()
    cid = c_del["conversation_id"]
    async with AsyncSessionLocal() as db:
        db.add(Message(conversation_id=cid, user_id=me["id"], role="user", content="需要清理的消息"))
        db.add(ConversationSummary(conversation_id=cid, user_id=me["id"], summary="摘要"))
        await db.commit()

    res_del = await client.delete(
        f"/api/v1/folders/{f_del['id']}?mode=delete_conversations", headers=headers
    )
    assert res_del.status_code == 200
    assert res_del.json()["affected_conversations"] == 1

    async with AsyncSessionLocal() as db:
        from sqlalchemy import select

        conv_left = (await db.execute(select(Conversation).where(Conversation.id == cid))).scalar_one_or_none()
        msgs_left = (await db.execute(select(Message).where(Message.conversation_id == cid))).scalars().all()
        sums_left = (
            await db.execute(
                select(ConversationSummary).where(ConversationSummary.conversation_id == cid)
            )
        ).scalars().all()
        arts = (await db.execute(select(Artifact).where(Artifact.user_id == me["id"]))).scalars().all()
        assert conv_left is None
        assert msgs_left == []
        assert sums_left == []
        assert any(a.conversation_id is None for a in arts)


@pytest.mark.asyncio
async def test_patch_bulk_action_search_and_api_scopes(client: AsyncClient) -> None:
    headers = await _auth_headers(client)
    me = (await client.get("/api/v1/auth/me", headers=headers)).json()

    folder = (await client.post("/api/v1/folders", json={"name": "法务合规"}, headers=headers)).json()
    c1 = (
        await client.post(
            "/api/v1/chat/conversations",
            json={"title": "合同审查记录", "create_artifact": False},
            headers=headers,
        )
    ).json()["conversation_id"]
    c2 = (
        await client.post(
            "/api/v1/chat/conversations",
            json={"title": "日常问答", "create_artifact": False},
            headers=headers,
        )
    ).json()["conversation_id"]

    async with AsyncSessionLocal() as db:
        db.add(
            Message(
                conversation_id=c2,
                user_id=me["id"],
                role="assistant",
                content="关于不可抗力条款与违约金上限的标准表述如下。",
            )
        )
        await db.commit()

    # PATCH rename, pin, move to folder, then move back to null
    patched = await client.patch(
        f"/api/v1/chat/conversations/{c1}",
        json={"title": "MSA 合同终审", "folder_id": folder["id"], "is_pinned": True},
        headers=headers,
    )
    assert patched.status_code == 200
    assert patched.json()["title"] == "MSA 合同终审"
    assert patched.json()["folder_id"] == folder["id"]
    assert patched.json()["is_pinned"] is True

    # Global cross-conversation search hits both title and message body
    hits_title = (
        await client.get("/api/v1/chat/search?q=合同终审", headers=headers)
    ).json()["items"]
    assert any(h["conversation_id"] == c1 and h["match_type"] == "title" for h in hits_title)

    hits_msg = (
        await client.get("/api/v1/chat/search?q=不可抗力", headers=headers)
    ).json()["items"]
    matched_msg = next(h for h in hits_msg if h["conversation_id"] == c2)
    assert matched_msg["match_type"] == "message"
    assert "不可抗力" in matched_msg["snippet"]

    # Bulk move -> archive -> exclude from active & default search -> unarchive -> delete
    bm = await client.post(
        "/api/v1/chat/conversations/bulk-action",
        json={"conversation_ids": [c1, c2], "action": "move", "folder_id": folder["id"]},
        headers=headers,
    )
    assert bm.status_code == 200 and bm.json()["affected"] == 2

    ba = await client.post(
        "/api/v1/chat/conversations/bulk-action",
        json={"conversation_ids": [c2], "action": "archive"},
        headers=headers,
    )
    assert ba.status_code == 200
    active_list = (await client.get("/api/v1/chat/conversations", headers=headers)).json()
    assert active_list["archived_count"] >= 1
    assert all(c["conversation_id"] != c2 for c in active_list["conversations"])

    # Archived excluded from default search, included when include_archived=true
    search_no_arch = (await client.get("/api/v1/chat/search?q=不可抗力", headers=headers)).json()["items"]
    assert all(h["conversation_id"] != c2 for h in search_no_arch)
    search_with_arch = (
        await client.get("/api/v1/chat/search?q=不可抗力&include_archived=true", headers=headers)
    ).json()["items"]
    assert any(h["conversation_id"] == c2 for h in search_with_arch)

    bu = await client.post(
        "/api/v1/chat/conversations/bulk-action",
        json={"conversation_ids": [c2], "action": "unarchive"},
        headers=headers,
    )
    assert bu.status_code == 200

    bd = await client.post(
        "/api/v1/chat/conversations/bulk-action",
        json={"conversation_ids": [c1, c2], "action": "delete"},
        headers=headers,
    )
    assert bd.status_code == 200 and bd.json()["affected"] == 2

    # API Key scope boundaries
    dec_search, req_search = resolve_route_policy("GET", "/api/v1/chat/search")
    assert dec_search == "require_all" and req_search == ["chat:read"]
    assert check_api_key_scopes(["chat:read"], dec_search, req_search) is True
    assert check_api_key_scopes(["knowledge:read"], dec_search, req_search) is False

    dec_reorder, req_reorder = resolve_route_policy("POST", "/api/v1/folders/reorder")
    assert dec_reorder == "require_all" and req_reorder == ["chat:write"]
    dec_patch, req_patch = resolve_route_policy("PATCH", "/api/v1/chat/conversations/abc")
    assert dec_patch == "require_all" and req_patch == ["chat:write"]
    dec_bulk, req_bulk = resolve_route_policy("POST", "/api/v1/chat/conversations/bulk-action")
    assert dec_bulk == "require_all" and req_bulk == ["chat:write"]
