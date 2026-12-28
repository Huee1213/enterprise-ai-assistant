"""Tests for LangGraph 1.x StateGraph, HITL interrupt/resume, tool timing, and MCP CRUD encryption."""

from __future__ import annotations

from typing import Any

from httpx import AsyncClient
from langchain_core.messages import AIMessage
from langchain_core.tools import tool

from app.agent import graph as agent_graph
from app.agent.checkpointer import init_checkpointer
from app.agent.mcp_client import LoadedMcpTool
from tests.conftest import login_as


class _SequenceFakeLLM:
    def __init__(self, responses: list[AIMessage]) -> None:
        self._responses = list(responses)
        self._idx = 0

    def bind_tools(self, _tools: list[Any]) -> _SequenceFakeLLM:
        return self

    async def ainvoke(self, _messages: list[Any]) -> AIMessage:
        msg = self._responses[min(self._idx, len(self._responses) - 1)]
        self._idx += 1
        return msg


async def test_langgraph_hitl_interrupt_and_resume(db_session) -> None:
    await init_checkpointer()
    executed: list[str] = []

    @tool("dangerous_delete")
    async def dangerous_delete(target_id: str) -> str:
        """Delete an external record."""
        executed.append(target_id)
        return f"deleted:{target_id}"

    fake_mcp = LoadedMcpTool(
        tool=dangerous_delete,
        server_id="srv-1",
        server_name="crm-mcp",
        require_approval=True,
    )
    fake_llm = _SequenceFakeLLM(
        [
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "tc_1",
                        "name": "dangerous_delete",
                        "args": {"target_id": "rec-42"},
                    }
                ],
            ),
            AIMessage(content="已完成删除操作。"),
        ]
    )
    cfg = {
        "system_prompt": "test",
        "enable_knowledge_search": False,
        "enable_web_search": False,
        "enable_summarize": False,
        "enable_time_tool": False,
        "enable_mcp_tools": True,
        "enable_checkpointer": True,
        "enable_hitl": True,
        "max_tool_rounds": 4,
    }

    events_1: list[tuple[str, Any]] = []
    async for ev, data in agent_graph.stream_agent_turn(
        db_session,
        query="删除 rec-42",
        conversation_id="conv-hitl-test",
        cfg=cfg,
        allowed_kb_ids=[],
        memory_context="",
        recent_history=[],
        llm_override=fake_llm,
        mcp_tools_override=[fake_mcp],
    ):
        events_1.append((ev, data))

    assert any(ev == "approval_required" for ev, _ in events_1)
    assert executed == []  # Tool must NOT execute before approval!

    # Now resume with approved=True
    events_2: list[tuple[str, Any]] = []
    async for ev, data in agent_graph.resume_agent_turn(
        db_session,
        conversation_id="conv-hitl-test",
        approved=True,
        reason="",
        cfg=cfg,
        allowed_kb_ids=[],
        llm_override=fake_llm,
        mcp_tools_override=[fake_mcp],
    ):
        events_2.append((ev, data))

    assert executed == ["rec-42"]
    assert any(ev == "step" and d["source"] == "mcp" for ev, d in events_2)
    assert any(ev == "token" and "已完成删除操作" in d for ev, d in events_2)


async def test_mcp_server_crud_and_header_masking(client: AsyncClient) -> None:
    admin_auth = await login_as(client)
    hdr = {"Authorization": f"Bearer {admin_auth['access_token']}"}

    create_resp = await client.post(
        "/api/v1/mcp/servers",
        headers=hdr,
        json={
            "name": "erp-tools",
            "description": "ERP 远程工具",
            "transport": "streamable_http",
            "url": "https://example.com/mcp",
            "headers": {"Authorization": "Bearer super-secret-token-9999"},
            "enabled": True,
            "require_approval": True,
            "timeout_seconds": 25,
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    srv = create_resp.json()
    assert "super-secret-token-9999" not in srv["headers_masked"]["Authorization"]
    assert "•" in srv["headers_masked"]["Authorization"]

    # Update while passing masked header preserves secret
    upd = await client.put(
        f"/api/v1/mcp/servers/{srv['id']}",
        headers=hdr,
        json={"description": "已更新描述", "headers": srv["headers_masked"]},
    )
    assert upd.status_code == 200
    assert upd.json()["description"] == "已更新描述"
    assert "•" in upd.json()["headers_masked"]["Authorization"]

    lst = await client.get("/api/v1/mcp/servers", headers=hdr)
    assert lst.status_code == 200
    assert len(lst.json()) == 1

    dele = await client.delete(f"/api/v1/mcp/servers/{srv['id']}", headers=hdr)
    assert dele.status_code == 200


async def test_agent_multi_turn_no_duplicate_system_and_no_double_tokens(db_session) -> None:
    from langchain_core.messages import AIMessageChunk, SystemMessage

    await init_checkpointer()
    captured_calls: list[list[Any]] = []

    class _RecordingStreamLLM:
        def bind_tools(self, _tools: list[Any]) -> _RecordingStreamLLM:
            return self

        async def ainvoke(self, messages: list[Any]) -> AIMessage:
            captured_calls.append(list(messages))
            turn = len(captured_calls)
            return AIMessage(
                content=f"turn-{turn}-ok",
                usage_metadata={
                    "input_tokens": 100,
                    "output_tokens": 25,
                    "total_tokens": 125,
                },
            )

        async def astream(self, messages: list[Any]):
            captured_calls.append(list(messages))
            turn = len(captured_calls)
            yield AIMessageChunk(
                content=f"turn-{turn}-ok",
                usage_metadata={
                    "input_tokens": 100,
                    "output_tokens": 25,
                    "total_tokens": 125,
                },
            )

    cfg = {
        "system_prompt": "系统指令",
        "enable_knowledge_search": False,
        "enable_web_search": False,
        "enable_summarize": False,
        "enable_time_tool": False,
        "enable_mcp_tools": False,
        "enable_checkpointer": True,
        "enable_hitl": False,
        "max_tool_rounds": 3,
    }
    llm = _RecordingStreamLLM()

    usage_1: dict[str, Any] = {}
    async for ev, data in agent_graph.stream_agent_turn(
        db_session,
        query="第一轮问题",
        conversation_id="conv-dedup-test",
        cfg=cfg,
        allowed_kb_ids=[],
        memory_context="",
        recent_history=[],
        llm_override=llm,
        mcp_tools_override=[],
    ):
        if ev == "_summary":
            usage_1 = data["usage"]

    assert usage_1["prompt_tokens"] == 100
    assert usage_1["completion_tokens"] == 25

    usage_2: dict[str, Any] = {}
    async for ev, data in agent_graph.stream_agent_turn(
        db_session,
        query="第二轮问题",
        conversation_id="conv-dedup-test",
        cfg=cfg,
        allowed_kb_ids=[],
        memory_context="",
        recent_history=[
            {"role": "user", "content": "第一轮问题"},
            {"role": "assistant", "content": "turn-1-ok"},
        ],
        llm_override=llm,
        mcp_tools_override=[],
    ):
        if ev == "_summary":
            usage_2 = data["usage"]

    assert len(captured_calls) >= 2
    second_turn_msgs = captured_calls[1]
    sys_msgs = [m for m in second_turn_msgs if isinstance(m, SystemMessage)]
    assert len(sys_msgs) == 1
    turn1_human_count = sum(1 for m in second_turn_msgs if getattr(m, "content", "") == "第一轮问题")
    assert turn1_human_count == 1
    assert usage_2["prompt_tokens"] == 100
    assert usage_2["completion_tokens"] == 25


async def test_mcp_hitl_tools_per_tool_override(monkeypatch) -> None:
    from types import SimpleNamespace

    from app.agent import mcp_client

    @tool("safe_read")
    async def safe_read() -> str:
        """Read-only tool."""
        return "ok"

    @tool("danger_write")
    async def danger_write() -> str:
        """Mutating tool."""
        return "written"

    class _FakeMCPClient:
        def __init__(self, _conns: dict[str, Any]) -> None:
            pass

        async def get_tools(self) -> list[Any]:
            return [safe_read, danger_write]

    monkeypatch.setattr("langchain_mcp_adapters.client.MultiServerMCPClient", _FakeMCPClient)

    srv = SimpleNamespace(
        id="srv-hitl",
        name="ops",
        enabled=True,
        transport="streamable_http",
        url="https://example.com/mcp",
        headers_encrypted="",
        timeout_seconds=10,
        require_approval=False,
        hitl_tools=["danger_write"],
    )
    loaded = await mcp_client.load_enabled_mcp_tools([srv])
    by_name = {item.tool.name: item.require_approval for item in loaded}
    assert by_name == {"safe_read": False, "danger_write": True}

