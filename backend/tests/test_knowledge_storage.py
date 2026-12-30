"""Comprehensive tests for Knowledge Base & Storage governance enhancement (0011)."""

from __future__ import annotations

from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core.api_scopes import resolve_route_policy
from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.storage import get_doc_storage
from app.documents.chunker import chunk_text, preview_chunks
from app.models.knowledge import Document, DocumentChunk
from app.models.platform import BackgroundJob
from tests.conftest import login_as


async def _admin_hdr(client: AsyncClient) -> dict[str, str]:
    tok = await login_as(client)
    return {"Authorization": f"Bearer {tok['access_token']}"}


async def _create_user_and_login(
    client: AsyncClient,
    admin_hdr: dict[str, str],
    *,
    username: str,
    department: str,
    role: str = "employee",
    permissions: list[str] | None = None,
) -> tuple[str, dict[str, str]]:
    res = await client.post(
        "/api/v1/users",
        headers=admin_hdr,
        json={
            "username": username,
            "password": "Password@123",
            "display_name": username,
            "department": department,
            "role": role,
        },
    )
    assert res.status_code == 201, res.text
    uid = res.json()["id"]
    if permissions:
        perm_res = await client.put(
            f"/api/v1/auth/admins/{uid}/permissions",
            headers=admin_hdr,
            json={"permissions": permissions},
        )
        assert perm_res.status_code == 200, perm_res.text
    tok = await login_as(client, username=username, password="Password@123")
    return uid, {"Authorization": f"Bearer {tok['access_token']}"}


def test_chunk_strategies_and_preview() -> None:
    md = "# 标题一\n\n第一段内容比较简短。\n\n## 标题二\n\n第二段继续补充说明。"
    c_md = chunk_text(md, chunk_size=200, chunk_overlap=20, is_markdown=True, strategy="smart_markdown")
    assert len(c_md) >= 1
    assert any("h1" in ch.metadata or "h2" in ch.metadata for ch in c_md)

    rec = "第一段---第二段---第三段"
    c_rec = chunk_text(rec, chunk_size=100, chunk_overlap=0, strategy="recursive", custom_separator="---")
    assert len(c_rec) >= 1

    para_text = "段落A。\n\n段落B。\n\n段落C。"
    c_para = chunk_text(para_text, chunk_size=100, chunk_overlap=0, strategy="paragraph")
    assert len(c_para) == 1
    assert c_para[0].metadata.get("chunk_type") == "paragraph"

    qa_text = "Q: 年假几天？\nA: 每年 10 天。\n\nQ: 病假如何申请？\nA: 提交医院证明即可。"
    c_qa = chunk_text(qa_text, chunk_size=200, chunk_overlap=0, strategy="qa_pair")
    assert len(c_qa) == 2
    assert all(ch.metadata.get("chunk_type") == "qa" for ch in c_qa)

    prev = preview_chunks(qa_text, strategy="qa_pair", chunk_size=200, chunk_overlap=0)
    assert prev["total_chunks"] == 2
    assert prev["total_tokens"] > 0
    assert prev["truncated"] is False


def test_api_key_scope_policies_for_new_routes() -> None:
    assert resolve_route_policy("POST", "/api/v1/knowledge/storage/cleanup-orphans") == (
        "hard_blocked",
        [],
    )
    assert resolve_route_policy("POST", "/api/v1/knowledge/retrieve-to-eval") == (
        "require_all",
        ["knowledge:read", "evals:write"],
    )
    assert resolve_route_policy("POST", "/api/v1/knowledge/chunk-preview") == (
        "require_all",
        ["knowledge:read"],
    )
    assert resolve_route_policy("POST", "/api/v1/knowledge/bases/kb-1/reindex") == (
        "require_all",
        ["knowledge:write"],
    )


@pytest.mark.asyncio
async def test_department_acl_and_member_write_isolation(client: AsyncClient) -> None:
    ahdr = await _admin_hdr(client)
    rd_uid, rd_hdr = await _create_user_and_login(
        client,
        ahdr,
        username="rd_alice",
        department="研发部",
        role="admin",
        permissions=["knowledge.view", "knowledge.upload", "knowledge.delete"],
    )
    _, fin_hdr = await _create_user_and_login(
        client,
        ahdr,
        username="fin_bob",
        department="财务部",
        role="employee",
    )

    # Admin checks kb governance helper endpoints
    depts_resp = await client.get("/api/v1/knowledge/departments", headers=ahdr)
    assert depts_resp.status_code == 200
    assert "研发部" in depts_resp.json()["items"]

    cand_resp = await client.get("/api/v1/knowledge/member-candidates?q=rd_alice", headers=ahdr)
    assert cand_resp.status_code == 200
    assert any(u["username"] == "rd_alice" for u in cand_resp.json()["items"])

    # Create department-scoped KB for 研发部
    dept_kb = await client.post(
        "/api/v1/knowledge/bases",
        headers=ahdr,
        json={
            "name": "研发规范库",
            "description": "仅研发部可见",
            "visibility": "department",
            "allowed_departments": ["研发部"],
            "chunk_size": 500,
            "chunk_overlap": 50,
            "chunk_strategy": "smart_markdown",
        },
    )
    assert dept_kb.status_code == 201, dept_kb.text
    dept_kb_id = dept_kb.json()["id"]

    # rd_alice sees it, fin_bob does not
    rd_kbs = (await client.get("/api/v1/knowledge/bases", headers=rd_hdr)).json()
    assert dept_kb_id in [k["id"] for k in rd_kbs]
    fin_kbs = (await client.get("/api/v1/knowledge/bases", headers=fin_hdr)).json()
    assert dept_kb_id not in [k["id"] for k in fin_kbs]

    # user_service.list_user_knowledge_bases reflects department visibility too
    rd_audit_kbs = (await client.get(f"/api/v1/users/{rd_uid}/knowledge-bases", headers=ahdr)).json()
    assert any(k["kb_id"] == dept_kb_id and k["role"] == "department" for k in rd_audit_kbs)

    # Create restricted KB and add rd_alice as viewer (read-only)
    rest_kb = await client.post(
        "/api/v1/knowledge/bases",
        headers=ahdr,
        json={
            "name": "合规受限库",
            "visibility": "restricted",
            "chunk_size": 500,
            "chunk_overlap": 50,
        },
    )
    assert rest_kb.status_code == 201
    rest_kb_id = rest_kb.json()["id"]

    mem_res = await client.put(
        f"/api/v1/knowledge/bases/{rest_kb_id}/members",
        headers=ahdr,
        json={"members": [{"user_id": rd_uid, "role": "viewer"}]},
    )
    assert mem_res.status_code == 200

    # viewer cannot upload
    denied = await client.post(
        f"/api/v1/knowledge/bases/{rest_kb_id}/documents/upload",
        headers=rd_hdr,
        files={"file": ("deny.txt", b"secret content", "text/plain")},
    )
    assert denied.status_code == 403

    # Upgrade to editor -> upload succeeds
    mem_up = await client.put(
        f"/api/v1/knowledge/bases/{rest_kb_id}/members",
        headers=ahdr,
        json={"members": [{"user_id": rd_uid, "role": "editor"}]},
    )
    assert mem_up.status_code == 200
    allowed = await client.post(
        f"/api/v1/knowledge/bases/{rest_kb_id}/documents/upload",
        headers=rd_hdr,
        files={"file": ("allow.txt", "合规检查清单正文".encode(), "text/plain")},
    )
    assert allowed.status_code == 202, allowed.text


@pytest.mark.asyncio
async def test_duplicate_policy_text_replace_quota_and_batch_actions(
    client: AsyncClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path / "docs"))
    ahdr = await _admin_hdr(client)

    kb1 = (
        await client.post(
            "/api/v1/knowledge/bases",
            headers=ahdr,
            json={
                "name": "主库",
                "visibility": "public",
                "chunk_size": 500,
                "chunk_overlap": 50,
                "storage_quota_mb": 1,
            },
        )
    ).json()
    kb2 = (
        await client.post(
            "/api/v1/knowledge/bases",
            headers=ahdr,
            json={"name": "归档目标库", "visibility": "public", "chunk_size": 500, "chunk_overlap": 50},
        )
    ).json()
    kb1_id, kb2_id = kb1["id"], kb2["id"]

    # Exceeding 1MB quota is rejected
    oversized = b"x" * (1024 * 1024 + 16)
    quota_res = await client.post(
        f"/api/v1/knowledge/bases/{kb1_id}/documents/upload",
        headers=ahdr,
        files={"file": ("big.txt", oversized, "text/plain")},
    )
    assert quota_res.status_code == 400
    assert quota_res.json()["code"] == "KB_STORAGE_QUOTA_EXCEEDED"

    # Initial upload
    raw = "报销标准为每晚 600 元。".encode()
    up1 = await client.post(
        f"/api/v1/knowledge/bases/{kb1_id}/documents/upload",
        headers=ahdr,
        files={"file": ("travel.txt", raw, "text/plain")},
    )
    assert up1.status_code == 202
    doc_id = up1.json()["id"]

    # duplicate_policy=skip returns same doc without incrementing version
    up_skip = await client.post(
        f"/api/v1/knowledge/bases/{kb1_id}/documents/upload?duplicate_policy=skip",
        headers=ahdr,
        files={"file": ("travel_copy.txt", raw, "text/plain")},
    )
    assert up_skip.status_code == 202
    assert up_skip.json()["id"] == doc_id
    assert up_skip.json()["duplicate_action"] == "skipped"

    # duplicate_policy=reject returns 409
    up_rej = await client.post(
        f"/api/v1/knowledge/bases/{kb1_id}/documents/upload?duplicate_policy=reject",
        headers=ahdr,
        files={"file": ("travel_dup.txt", raw, "text/plain")},
    )
    assert up_rej.status_code == 409

    # duplicate_policy=overwrite increments version
    up_ov = await client.post(
        f"/api/v1/knowledge/bases/{kb1_id}/documents/upload?duplicate_policy=overwrite",
        headers=ahdr,
        files={"file": ("travel.txt", "报销标准更新为每晚 700 元。".encode(), "text/plain")},
    )
    assert up_ov.status_code == 202
    assert up_ov.json()["id"] == doc_id
    assert up_ov.json()["version"] == 2
    assert up_ov.json()["duplicate_action"] == "overwritten"

    # Online text document creation
    txt_res = await client.post(
        f"/api/v1/knowledge/bases/{kb1_id}/documents/text",
        headers=ahdr,
        json={
            "title": "值班手册",
            "content": "# 值班制度\n\n周末值班补贴每天 300 元。",
            "format": "md",
            "tags": ["HR", "制度"],
        },
    )
    assert txt_res.status_code == 202, txt_res.text
    note_id = txt_res.json()["id"]
    assert txt_res.json()["source_type"] == "manual_text"
    assert txt_res.json()["tags"] == ["HR", "制度"]

    # Replace file increments version
    rep_res = await client.post(
        f"/api/v1/knowledge/documents/{note_id}/replace",
        headers=ahdr,
        files={"file": ("值班手册_v2.md", "# 值班制度\n\n周末值班补贴每天 400 元。".encode(), "text/markdown")},
    )
    assert rep_res.status_code == 202
    assert rep_res.json()["version"] == 2

    # Batch disable hides doc from retrieval
    dis = await client.post(
        "/api/v1/knowledge/documents/batch-action",
        headers=ahdr,
        json={"ids": [note_id], "action": "disable"},
    )
    assert dis.status_code == 200 and dis.json()["affected"] == 1
    hits_disabled = (
        await client.post(
            "/api/v1/knowledge/retrieve-test",
            headers=ahdr,
            json={"query": "周末值班补贴", "kb_ids": [kb1_id], "mode": "keyword"},
        )
    ).json()
    assert all(h["doc_id"] != note_id for h in hits_disabled)

    # Batch enable restores retrieval
    await client.post(
        "/api/v1/knowledge/documents/batch-action",
        headers=ahdr,
        json={"ids": [note_id], "action": "enable"},
    )
    hits_enabled_resp = await client.post(
        "/api/v1/knowledge/retrieve-test",
        headers=ahdr,
        json={"query": "周末值班补贴", "kb_ids": [kb1_id], "mode": "keyword"},
    )
    assert "x-retrieval-latency-ms" in hits_enabled_resp.headers
    assert any(h["doc_id"] == note_id for h in hits_enabled_resp.json())

    # Move doc to kb2 migrates storage & chunks
    mv = await client.post(
        "/api/v1/knowledge/documents/batch-action",
        headers=ahdr,
        json={"ids": [note_id], "action": "move", "target_kb_id": kb2_id},
    )
    assert mv.status_code == 200 and mv.json()["affected"] == 1
    kb2_docs = (await client.get(f"/api/v1/knowledge/bases/{kb2_id}/documents", headers=ahdr)).json()
    assert any(d["id"] == note_id for d in kb2_docs)


@pytest.mark.asyncio
async def test_chunk_crud_rechunk_preserve_bindings_orphans_and_eval_bridge(
    client: AsyncClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path / "docs"))
    ahdr = await _admin_hdr(client)

    kb = (
        await client.post(
            "/api/v1/knowledge/bases",
            headers=ahdr,
            json={
                "name": "测试治理库",
                "visibility": "public",
                "chunk_size": 300,
                "chunk_overlap": 20,
                "chunk_strategy": "smart_markdown",
            },
        )
    ).json()
    kb_id = kb["id"]

    up = await client.post(
        f"/api/v1/knowledge/bases/{kb_id}/documents/text",
        headers=ahdr,
        json={"title": "手册", "content": "# 章节\n\n原始关键字甲乙丙。", "format": "md"},
    )
    assert up.status_code == 202
    doc_id = up.json()["id"]

    # Add manual chunk
    created_ch = await client.post(
        f"/api/v1/knowledge/documents/{doc_id}/chunks",
        headers=ahdr,
        json={"content": "手工补充规则：报销需在 30 天内提交。"},
    )
    assert created_ch.status_code == 201
    manual_id = created_ch.json()["id"]
    assert created_ch.json()["is_edited"] is True

    # Disable manual chunk -> hidden from retrieval
    await client.put(
        f"/api/v1/knowledge/documents/{doc_id}/chunks/{manual_id}",
        headers=ahdr,
        json={"is_enabled": False},
    )
    hits_off = (
        await client.post(
            "/api/v1/knowledge/retrieve-test",
            headers=ahdr,
            json={"query": "30 天内提交", "kb_ids": [kb_id], "mode": "keyword"},
        )
    ).json()
    assert all(h.get("chunk_id") != manual_id for h in hits_off)

    # Re-enable manual chunk and edit content
    upd = await client.put(
        f"/api/v1/knowledge/documents/{doc_id}/chunks/{manual_id}",
        headers=ahdr,
        json={"is_enabled": True, "content": "手工补充规则：报销需在 45 天内提交。"},
    )
    assert upd.status_code == 200

    # Rechunk KB preserving manual chunks
    re_res = await client.post(
        f"/api/v1/knowledge/bases/{kb_id}/reindex",
        headers=ahdr,
        json={"mode": "rechunk", "preserve_manual_chunks": True},
    )
    assert re_res.status_code == 202
    job_id = re_res.json()["job_id"]
    async with AsyncSessionLocal() as db:
        job = (await db.execute(select(BackgroundJob).where(BackgroundJob.id == job_id))).scalar_one()
        assert job.job_type == "kb_reindex"
        assert job.status == "completed"
        chunks = (
            await db.execute(select(DocumentChunk).where(DocumentChunk.doc_id == doc_id))
        ).scalars().all()
        assert any("45 天内提交" in c.content and c.is_edited for c in chunks)

    # Retrieve-to-eval bridge
    eval_res = await client.post(
        "/api/v1/knowledge/retrieve-to-eval",
        headers=ahdr,
        json={
            "new_dataset_name": "检索回归集",
            "query": "报销几天内提交",
            "expected": "45 天内提交",
            "context_hint": "手册#1",
            "kb_ids": [kb_id],
        },
    )
    assert eval_res.status_code == 200
    assert eval_res.json()["created_dataset"] is True

    # Storage diagnostics & orphan cleanup
    await get_doc_storage().save_bytes("orphan_dir/stale.txt", b"orphan-bytes")
    diag = (await client.get("/api/v1/knowledge/storage/diagnostics", headers=ahdr)).json()
    assert diag["orphan_count"] >= 1
    clean = (await client.post("/api/v1/knowledge/storage/cleanup-orphans", headers=ahdr)).json()
    assert clean["deleted_count"] >= 1
    assert clean["freed_bytes"] >= len(b"orphan-bytes")

    # Reembed KB with mocked embedding backend
    from app.services import embedding_service

    async def _fake_embed_texts(texts: list[str], _cfg: dict):
        return ([[0.1, 0.2, 0.3, 0.4] for _ in texts], 4, "mock-embed-v1")

    monkeypatch.setattr(
        embedding_service,
        "get_embedding_status",
        lambda _cfg: {"provider": "openai", "model": "mock-embed-v1", "ready": True, "reason": ""},
    )
    monkeypatch.setattr(embedding_service, "embed_texts", _fake_embed_texts)
    emb_res = await client.post(
        f"/api/v1/knowledge/bases/{kb_id}/reindex",
        headers=ahdr,
        json={"mode": "reembed", "preserve_manual_chunks": True},
    )
    assert emb_res.status_code == 202
    emb_job_id = emb_res.json()["job_id"]
    async with AsyncSessionLocal() as db:
        emb_job = (
            await db.execute(select(BackgroundJob).where(BackgroundJob.id == emb_job_id))
        ).scalar_one()
        assert emb_job.job_type == "kb_reindex"
        assert emb_job.status == "completed"
        doc_row = (await db.execute(select(Document).where(Document.id == doc_id))).scalar_one()
        assert doc_row.embedding_dim == 4
        assert doc_row.embedding_model == "mock-embed-v1"
        doc_chunks = (
            await db.execute(select(DocumentChunk).where(DocumentChunk.doc_id == doc_id))
        ).scalars().all()
        assert all(c.embedding_dim == 4 for c in doc_chunks)

    # Binding protection on delete (Agent binding -> 409; force=true -> deletes & detaches)
    agent_res = await client.post(
        "/api/v1/agents",
        headers=ahdr,
        json={"name": "绑定测试助手", "kb_ids": [kb_id]},
    )
    assert agent_res.status_code in (200, 201), agent_res.text
    del_conflict = await client.delete(f"/api/v1/knowledge/bases/{kb_id}", headers=ahdr)
    assert del_conflict.status_code == 409
    assert del_conflict.json()["code"] == "KB_IN_USE"

    del_force = await client.delete(f"/api/v1/knowledge/bases/{kb_id}?force=true", headers=ahdr)
    assert del_force.status_code == 200
    assert del_force.json()["detached_bindings"] >= 1

    # Confirm document and chunks cascade-deleted (including SQLite)
    async with AsyncSessionLocal() as db:
        rem = (await db.execute(select(Document).where(Document.id == doc_id))).scalar_one_or_none()
        assert rem is None
        rem_chunks = (
            await db.execute(select(DocumentChunk).where(DocumentChunk.doc_id == doc_id))
        ).scalars().all()
        assert rem_chunks == []
