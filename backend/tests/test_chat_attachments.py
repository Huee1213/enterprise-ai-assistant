"""Tests for ephemeral chat attachment parsing (never written to knowledge bases) and chat integration."""

from __future__ import annotations

import base64
import io
import json
import zipfile

from httpx import AsyncClient

from tests.conftest import login_as

# Minimal valid 1x1 PNG bytes
_TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+X2d8AAAAASUVORK5CYII="
)


def _make_pptx_bytes(text: str) -> bytes:
    buf = io.BytesIO()
    slide_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
        ' xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        "<p:cSld><p:spTree><p:sp><p:txBody>"
        f"<a:p><a:r><a:t>{text}</a:t></a:r></a:p>"
        "</p:txBody></p:sp></p:spTree></p:cSld></p:sld>"
    )
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("ppt/slides/slide1.xml", slide_xml)
    return buf.getvalue()


def _parse_sse_events(body: str) -> list[dict]:
    events: list[dict] = []
    for line in body.splitlines():
        if line.startswith("data: "):
            events.append(json.loads(line[6:]))
    return events


async def test_chat_attachments_parse_stream_isolation_and_delete(client: AsyncClient) -> None:
    admin_auth = await login_as(client)
    ahdr = {"Authorization": f"Bearer {admin_auth['access_token']}"}

    # Create a regular employee with NO knowledge.upload permission
    resp = await client.post(
        "/api/v1/users",
        headers=ahdr,
        json={"username": "bob_att", "password": "Bob@12345", "display_name": "Bob"},
    )
    assert resp.status_code == 201
    bob_auth = await login_as(client, username="bob_att", password="Bob@12345")
    bhdr = {"Authorization": f"Bearer {bob_auth['access_token']}"}

    # Snapshot KB document count before parsing chat attachments
    kbs_before = (await client.get("/api/v1/knowledge/bases", headers=ahdr)).json()
    docs_before = sum(int(k.get("doc_count") or 0) for k in kbs_before)

    # Regular employee parses .md, .pptx, and .png as temporary chat attachments
    parse_resp = await client.post(
        "/api/v1/chat/attachments/parse",
        headers=bhdr,
        files=[
            ("files", ("guide.md", "# 报销规则\n\n差旅住宿标准 600 元。".encode(), "text/markdown")),
            (
                "files",
                (
                    "deck.pptx",
                    _make_pptx_bytes("季度营收同比增长 32%"),
                    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
                ),
            ),
            ("files", ("chart.png", _TINY_PNG, "image/png")),
        ],
        data={
            "relative_paths": [
                "财务资料/guide.md",
                "财务资料\\deck.pptx",
                "财务资料/chart.png",
            ]
        },
    )
    assert parse_resp.status_code == 200, parse_resp.text
    parsed = parse_resp.json()
    assert parsed["total"] == 3
    assert parsed["ready"] == 3
    assert parsed["failed"] == 0
    items = parsed["items"]
    assert all(item["status"] == "ready" for item in items)
    assert items[0]["relative_path"] == "财务资料/guide.md"
    assert items[1]["relative_path"] == "财务资料/deck.pptx"
    assert items[2]["kind"] == "image"
    assert "data_url" not in items[2]
    att_ids = [item["id"] for item in items]

    # Verify nothing was written to any Knowledge Base
    kbs_after = (await client.get("/api/v1/knowledge/bases", headers=ahdr)).json()
    docs_after = sum(int(k.get("doc_count") or 0) for k in kbs_after)
    assert docs_after == docs_before

    # Send chat stream with empty message and attachment_ids
    stream_resp = await client.post(
        "/api/v1/chat/stream",
        headers=bhdr,
        json={"message": "", "mode": "agent", "attachment_ids": att_ids},
    )
    assert stream_resp.status_code == 200, stream_resp.text
    events = _parse_sse_events(stream_resp.text)
    meta_ev = next(e for e in events if e["event"] == "meta")
    conv_id = meta_ev["data"]["conversation_id"]
    sources_ev = next(e for e in events if e["event"] == "sources")
    assert all(s["kb_name"] == "对话附件" for s in sources_ev["data"])
    tokens_text = "".join(str(e["data"]) for e in events if e["event"] == "token")
    assert "财务资料/guide.md" in tokens_text
    assert "季度营收同比增长 32%" in tokens_text
    assert "未存入知识库" in tokens_text

    # Verify conversation history keeps attachment metadata on user message
    hist_resp = await client.get(f"/api/v1/chat/conversations/{conv_id}", headers=bhdr)
    assert hist_resp.status_code == 200
    messages = hist_resp.json()["messages"]
    user_msg = next(m for m in messages if m["role"] == "user")
    assert len(user_msg["attachments"]) == 3
    assert user_msg["sources"] == []

    # Verify strict user isolation: admin cannot read bob's attachment IDs
    iso_resp = await client.post(
        "/api/v1/chat/stream",
        headers=ahdr,
        json={"message": "看看别人上传了什么", "mode": "agent", "attachment_ids": att_ids},
    )
    assert iso_resp.status_code == 200
    iso_events = _parse_sse_events(iso_resp.text)
    iso_tokens = "".join(str(e["data"]) for e in iso_events if e["event"] == "token")
    assert "季度营收同比增长 32%" not in iso_tokens

    # Verify delete endpoint cleans up attachment
    del_resp = await client.delete(f"/api/v1/chat/attachments/{att_ids[0]}", headers=bhdr)
    assert del_resp.status_code == 200
    assert del_resp.json()["status"] == "deleted"
