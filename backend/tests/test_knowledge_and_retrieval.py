"""Tests for multi-KB ACL isolation, document ingestion, jieba chunking, and hybrid RRF retrieval."""

from __future__ import annotations

from httpx import AsyncClient

from app.documents.chunker import chunk_text, tokenize_for_search
from app.services.retrieval_service import compute_rrf_score
from tests.conftest import login_as


def test_chunking_and_jieba_tokenization() -> None:
    md = "# 报销制度\n\n员工差旅住宿标准为每晚 500 元。\n\n## 审批流程\n\n超过 5000 元需总监审批。"
    chunks = chunk_text(md, chunk_size=200, chunk_overlap=20, is_markdown=True)
    assert len(chunks) >= 1
    toks = tokenize_for_search("差旅住宿标准报销")
    assert "差旅" in toks or "住宿" in toks or "报销" in toks
    assert compute_rrf_score(1, 1) > compute_rrf_score(1, None) > compute_rrf_score(5, None)


async def test_multi_kb_acl_ingestion_and_retrieve_test(client: AsyncClient) -> None:
    admin_auth = await login_as(client)
    ahdr = {"Authorization": f"Bearer {admin_auth['access_token']}"}

    # Create employee bob
    resp = await client.post(
        "/api/v1/users",
        headers=ahdr,
        json={"username": "bob_user", "password": "Bob@12345", "display_name": "Bob"},
    )
    assert resp.status_code == 201
    bob_auth = await login_as(client, username="bob_user", password="Bob@12345")
    bhdr = {"Authorization": f"Bearer {bob_auth['access_token']}"}

    # Admin sees default public KB
    kbs_admin = (await client.get("/api/v1/knowledge/bases", headers=ahdr)).json()
    assert len(kbs_admin) == 1
    public_kb_id = kbs_admin[0]["id"]

    # Create restricted KB
    r_kb = await client.post(
        "/api/v1/knowledge/bases",
        headers=ahdr,
        json={
            "name": "高管机密库",
            "description": "仅授权成员可见",
            "visibility": "restricted",
            "chunk_size": 500,
            "chunk_overlap": 50,
        },
    )
    assert r_kb.status_code == 201
    secret_kb_id = r_kb.json()["id"]

    # Bob only sees public KB
    bob_kbs = (await client.get("/api/v1/knowledge/bases", headers=bhdr)).json()
    assert [k["id"] for k in bob_kbs] == [public_kb_id]

    # Upload markdown doc to public KB (ingested immediately via inline fallback in TESTING mode)
    md_bytes = "# 请假规定\n\n年假每年 10 天，病假需提供医院证明。".encode()
    up = await client.post(
        f"/api/v1/knowledge/bases/{public_kb_id}/documents/upload",
        headers=ahdr,
        files={"file": ("leave_policy.md", md_bytes, "text/markdown")},
    )
    assert up.status_code == 202, up.text
    doc = up.json()
    assert doc["status"] == "ready"
    assert doc["chunk_count"] >= 1

    # Retrieval playground finds the uploaded document via hybrid/keyword fallback
    hits = await client.post(
        "/api/v1/knowledge/retrieve-test",
        headers=ahdr,
        json={"query": "年假几天", "kb_ids": [public_kb_id], "mode": "hybrid", "top_k": 5},
    )
    assert hits.status_code == 200
    hit_list = hits.json()
    assert len(hit_list) >= 1
    assert hit_list[0]["source"] == "leave_policy.md"

    # Secret KB upload & detail check
    up_secret = await client.post(
        f"/api/v1/knowledge/bases/{secret_kb_id}/documents/upload",
        headers=ahdr,
        files={"file": ("exec.txt", "董事会收购计划保密".encode(), "text/plain")},
    )
    assert up_secret.status_code == 202

    # Bob cannot read secret KB via retrieve-test
    bob_hits = await client.post(
        "/api/v1/knowledge/retrieve-test",
        headers=bhdr,
        json={"query": "收购计划", "kb_ids": [secret_kb_id], "mode": "keyword"},
    )
    assert bob_hits.status_code == 403
