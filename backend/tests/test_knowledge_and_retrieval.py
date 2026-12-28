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


def _build_minimal_pptx_bytes(slide_text: str) -> bytes:
    import io
    import zipfile

    buf = io.BytesIO()
    slide_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
        ' xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        "<p:cSld><p:spTree><p:sp><p:txBody>"
        f"<a:p><a:r><a:t>{slide_text}</a:t></a:r></a:p>"
        "</p:txBody></p:sp></p:spTree></p:cSld></p:sld>"
    )
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("ppt/slides/slide1.xml", slide_xml)
    return buf.getvalue()


def test_parser_common_formats(tmp_path) -> None:
    from app.documents.parser import parse_file

    pptx_path = tmp_path / "deck.pptx"
    pptx_path.write_bytes(_build_minimal_pptx_bytes("季度汇报核心结论"))
    assert "幻灯片 1" in parse_file(pptx_path)
    assert "季度汇报核心结论" in parse_file(pptx_path)

    tsv_path = tmp_path / "data.tsv"
    tsv_path.write_text("部门\t预算\n研发\t100万\n", encoding="utf-8")
    assert "研发 | 100万" in parse_file(tsv_path)

    json_path = tmp_path / "cfg.json"
    json_path.write_text('{"name": "assistant"}', encoding="utf-8")
    assert '"name": "assistant"' in parse_file(json_path)

    htm_path = tmp_path / "page.htm"
    htm_path.write_text("<html><body><h1>标题</h1><script>bad()</script><p>正文</p></body></html>", encoding="utf-8")
    parsed_htm = parse_file(htm_path)
    assert "标题" in parsed_htm and "正文" in parsed_htm and "bad()" not in parsed_htm

    py_path = tmp_path / "sample.py"
    py_path.write_text("def greet():\n    return 'hi'\n", encoding="utf-8")
    assert "def greet():" in parse_file(py_path)


async def test_bulk_upload_with_folder_paths(client: AsyncClient) -> None:
    admin_auth = await login_as(client)
    ahdr = {"Authorization": f"Bearer {admin_auth['access_token']}"}
    kbs_admin = (await client.get("/api/v1/knowledge/bases", headers=ahdr)).json()
    kb_id = kbs_admin[0]["id"]

    pptx_bytes = _build_minimal_pptx_bytes("项目周报")
    resp = await client.post(
        f"/api/v1/knowledge/bases/{kb_id}/documents/upload-bulk",
        headers=ahdr,
        files=[
            ("files", ("docs/sub/guide.md", b"# Guide\n\nHello folder.", "text/markdown")),
            (
                "files",
                (
                    "reports\\deck.pptx",
                    pptx_bytes,
                    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
                ),
            ),
        ],
    )
    assert resp.status_code == 202, resp.text
    payload = resp.json()
    assert payload["total"] == 2
    assert payload["success"] == 2
    assert payload["failed"] == 0
    names = sorted(item["filename"] for item in payload["results"])
    assert names == ["deck.pptx", "guide.md"]


def test_build_or_tsquery_filters_stopwords_and_sanitizes() -> None:
    from app.services.retrieval_service import _build_or_tsquery

    q = _build_or_tsquery("一线 城市 住宿 上限 是 多少 & (test!)")
    terms = [t.strip() for t in q.split("|")]
    assert "一线" in terms
    assert "住宿" in terms
    assert "上限" in terms
    assert "test" in terms
    assert "是" not in terms
    assert "多少" not in terms
    assert "&" not in q and "(" not in q and ")" not in q

