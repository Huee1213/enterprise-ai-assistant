"""Explicit LangGraph 1.x StateGraph engine with AsyncPostgresSaver, MCP tools, HITL interrupts, and SSE streaming."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncGenerator
from typing import Annotated, Any, Literal, TypedDict

import structlog
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import BaseTool
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.types import Command, interrupt
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.checkpointer import get_checkpointer
from app.agent.llm_factory import build_chat_model
from app.agent.mcp_client import LoadedMcpTool, load_enabled_mcp_tools
from app.agent.tools import build_builtin_tools
from app.services import mcp_service, retrieval_service

logger = structlog.get_logger(__name__)


class AgentState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]
    tool_rounds: int
    last_approval_decision: dict[str, Any] | None


def _sse(event: str, data: Any) -> str:
    return f"data: {json.dumps({'event': event, 'data': data}, ensure_ascii=False)}\n\n"


def _extract_reasoning(chunk: Any) -> str:
    if hasattr(chunk, "content_blocks") and isinstance(chunk.content_blocks, list):
        for blk in chunk.content_blocks:
            if isinstance(blk, dict) and blk.get("type") == "reasoning":
                return str(blk.get("reasoning") or blk.get("text") or "")
    extra = getattr(chunk, "additional_kwargs", None) or {}
    if isinstance(extra, dict) and extra.get("reasoning_content"):
        return str(extra["reasoning_content"])
    return str(getattr(chunk, "reasoning_content", "") or "")


def _extract_text(msg: Any) -> str:
    if msg is None:
        return ""
    if hasattr(msg, "text") and isinstance(msg.text, str) and msg.text:
        return msg.text
    content = getattr(msg, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for blk in content:
            if isinstance(blk, str):
                parts.append(blk)
            elif isinstance(blk, dict) and blk.get("type") == "text":
                parts.append(str(blk.get("text") or ""))
        return "".join(parts)
    return ""


def _build_system_prompt(cfg: dict[str, Any], memory_context: str, history_hint: str = "") -> str:
    base = str(cfg.get("system_prompt") or "").strip() or (
        "你是企业 AI 知识助手。优先依据知识库回答并标注引用来源，简洁准确。"
    )
    parts = [base]
    if memory_context:
        parts.append(memory_context)
    if history_hint:
        parts.append(history_hint)
    return "\n\n".join(parts)


def build_agent_graph(
    *,
    llm: Any,
    builtin_tools: list[BaseTool],
    mcp_tools: list[LoadedMcpTool],
    max_rounds: int = 5,
    enable_hitl: bool = True,
    use_checkpointer: bool = True,
    step_sink: list[dict[str, Any]] | None = None,
):
    """Compile an explicit LangGraph 1.x StateGraph with optional HITL approval gate."""
    tool_map: dict[str, BaseTool] = {}
    tool_meta: dict[str, dict[str, Any]] = {}
    all_tools: list[BaseTool] = []

    for t in builtin_tools:
        tool_map[t.name] = t
        tool_meta[t.name] = {"source": "builtin", "server_name": "", "require_approval": False}
        all_tools.append(t)
    for mt in mcp_tools:
        tool_map[mt.tool.name] = mt.tool
        tool_meta[mt.tool.name] = {
            "source": "mcp",
            "server_name": mt.server_name,
            "require_approval": bool(mt.require_approval),
        }
        all_tools.append(mt.tool)

    bound_llm = llm.bind_tools(all_tools) if (all_tools and hasattr(llm, "bind_tools")) else llm

    async def agent_reason(state: AgentState) -> dict[str, Any]:
        resp = await bound_llm.ainvoke(state["messages"])
        return {"messages": [resp], "last_approval_decision": None}

    def route_after_agent(state: AgentState) -> Literal["approval_gate", "tool_executor", "__end__"]:
        if not state["messages"]:
            return END
        last = state["messages"][-1]
        tool_calls = getattr(last, "tool_calls", None) or []
        if not tool_calls:
            return END
        if state.get("tool_rounds", 0) >= max(1, max_rounds):
            return END
        if enable_hitl:
            needs_approval = any(
                tool_meta.get(tc.get("name", ""), {}).get("require_approval", False)
                for tc in tool_calls
            )
            if needs_approval:
                return "approval_gate"
        return "tool_executor"

    async def approval_gate(state: AgentState) -> dict[str, Any]:
        last = state["messages"][-1]
        tool_calls = getattr(last, "tool_calls", None) or []
        sensitive = [
            {
                "id": tc.get("id", ""),
                "name": tc.get("name", ""),
                "args": tc.get("args", {}),
                "server_name": tool_meta.get(tc.get("name", ""), {}).get("server_name", ""),
            }
            for tc in tool_calls
            if tool_meta.get(tc.get("name", ""), {}).get("require_approval", False)
        ]
        decision = interrupt(
            {
                "type": "tool_approval",
                "tools": sensitive,
            }
        )
        if not isinstance(decision, dict):
            decision = {"approved": bool(decision), "reason": ""}

        if not decision.get("approved"):
            reason = str(decision.get("reason") or "用户拒绝执行此工具调用")
            reject_msgs = [
                ToolMessage(
                    content=f"[已拒绝] 工具 {tc.get('name')} 未被执行：{reason}",
                    tool_call_id=tc.get("id") or f"call_{i}",
                    name=tc.get("name") or "",
                )
                for i, tc in enumerate(tool_calls)
            ]
            return {
                "messages": reject_msgs,
                "tool_rounds": state.get("tool_rounds", 0) + 1,
                "last_approval_decision": {"approved": False, "reason": reason},
            }

        return {"last_approval_decision": {"approved": True, "reason": ""}}

    def route_after_approval(state: AgentState) -> Literal["tool_executor", "agent_reason"]:
        dec = state.get("last_approval_decision") or {}
        if dec.get("approved"):
            return "tool_executor"
        return "agent_reason"

    async def tool_executor(state: AgentState) -> dict[str, Any]:
        last = state["messages"][-1]
        tool_calls = getattr(last, "tool_calls", None) or []
        results: list[ToolMessage] = []
        for idx, tc in enumerate(tool_calls):
            name = tc.get("name") or ""
            tc_id = tc.get("id") or f"call_{idx}"
            args = tc.get("args") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except Exception:
                    args = {"raw": args}
            meta = tool_meta.get(name, {"source": "builtin", "server_name": ""})
            t0 = time.perf_counter()
            tool_obj = tool_map.get(name)
            if tool_obj is None:
                output = f"未找到工具: {name}"
            else:
                try:
                    res = await tool_obj.ainvoke(args)
                    output = str(res)
                except Exception as exc:
                    output = f"工具执行失败: {str(exc)[:200]}"
            duration_ms = max(0, int((time.perf_counter() - t0) * 1000))
            if step_sink is not None:
                step_sink.append(
                    {
                        "tool_call_id": tc_id,
                        "name": name,
                        "source": meta["source"],
                        "server_name": meta["server_name"],
                        "args": args,
                        "output": output[:500],
                        "duration_ms": duration_ms,
                    }
                )
            results.append(ToolMessage(content=output, tool_call_id=tc_id, name=name))
        return {"messages": results, "tool_rounds": state.get("tool_rounds", 0) + 1}

    builder = StateGraph(AgentState)
    builder.add_node("agent_reason", agent_reason)
    builder.add_node("approval_gate", approval_gate)
    builder.add_node("tool_executor", tool_executor)

    builder.add_edge(START, "agent_reason")
    builder.add_conditional_edges(
        "agent_reason",
        route_after_agent,
        {"approval_gate": "approval_gate", "tool_executor": "tool_executor", END: END},
    )
    builder.add_conditional_edges(
        "approval_gate",
        route_after_approval,
        {"tool_executor": "tool_executor", "agent_reason": "agent_reason"},
    )
    builder.add_edge("tool_executor", "agent_reason")

    saver = get_checkpointer() if use_checkpointer else None
    return builder.compile(checkpointer=saver), tool_meta


async def _prepare_runtime(
    db: AsyncSession,
    cfg: dict[str, Any],
    *,
    allowed_kb_ids: list[str],
    captured_sources: list[dict[str, Any]],
) -> tuple[list[BaseTool], list[LoadedMcpTool]]:
    builtin_tools = build_builtin_tools(
        cfg, allowed_kb_ids=allowed_kb_ids, captured_sources=captured_sources
    )
    mcp_tools: list[LoadedMcpTool] = []
    if cfg.get("enable_mcp_tools", True):
        servers = await mcp_service.list_servers(db, enabled_only=True)
        mcp_tools = await load_enabled_mcp_tools(servers)
    return builtin_tools, mcp_tools


async def _consume_graph_stream(
    graph: Any,
    graph_input: Any,
    *,
    config: dict[str, Any],
    tool_meta: dict[str, dict[str, Any]],
    captured_sources: list[dict[str, Any]],
    step_sink: list[dict[str, Any]],
    run_start: float,
) -> AsyncGenerator[tuple[str, Any], None]:
    """Yield (event_name, event_data) from LangGraph stream_mode=['messages', 'updates']."""
    step_num = 0
    seen_tc_ids: set[str] = set()
    tool_args_by_id: dict[str, Any] = {}
    first_token_seen = False
    ttft_ms = 0
    prompt_tokens = 0
    completion_tokens = 0
    total_tokens = 0
    tool_calls_count = 0
    full_answer = ""
    full_reasoning = ""
    steps_out: list[dict[str, Any]] = []
    interrupted = False

    async for mode, chunk in graph.astream(
        graph_input, config=config, stream_mode=["messages", "updates"]
    ):
        if mode == "messages":
            msg, _metadata = chunk
            if isinstance(msg, AIMessage):
                reasoning = _extract_reasoning(msg)
                if reasoning:
                    full_reasoning += reasoning
                    yield ("reasoning", reasoning)
                txt = _extract_text(msg)
                if txt:
                    if not first_token_seen:
                        first_token_seen = True
                        ttft_ms = max(0, int((time.perf_counter() - run_start) * 1000))
                    full_answer += txt
                    yield ("token", txt)
                usage_meta = getattr(msg, "usage_metadata", None) or {}
                if isinstance(usage_meta, dict) and usage_meta:
                    prompt_tokens = max(prompt_tokens, int(usage_meta.get("input_tokens") or 0))
                    completion_tokens = max(
                        completion_tokens, int(usage_meta.get("output_tokens") or 0)
                    )
                    total_tokens = max(total_tokens, int(usage_meta.get("total_tokens") or 0))
        elif mode == "updates" and isinstance(chunk, dict):
            if "__interrupt__" in chunk:
                intr_tuple = chunk["__interrupt__"]
                if intr_tuple:
                    intr_obj = intr_tuple[0]
                    val = getattr(intr_obj, "value", intr_obj)
                    intr_id = getattr(intr_obj, "id", "") or str(uuid.uuid4())
                    interrupted = True
                    yield (
                        "approval_required",
                        {"interrupt_id": intr_id, **(val if isinstance(val, dict) else {"value": val})},
                    )
                continue

            for node_name, update in chunk.items():
                if not isinstance(update, dict):
                    continue
                if node_name == "agent_reason":
                    for am in update.get("messages", []):
                        if not isinstance(am, AIMessage):
                            continue
                        usage_meta = getattr(am, "usage_metadata", None) or {}
                        if isinstance(usage_meta, dict) and usage_meta:
                            prompt_tokens += int(usage_meta.get("input_tokens") or 0)
                            completion_tokens += int(usage_meta.get("output_tokens") or 0)
                            total_tokens += int(usage_meta.get("total_tokens") or 0)
                        for tc in getattr(am, "tool_calls", None) or []:
                            tc_name = tc.get("name") or ""
                            if not tc_name:
                                continue
                            tc_id = tc.get("id") or f"{tc_name}|{step_num}"
                            args = tc.get("args") or {}
                            tool_args_by_id[tc_id] = args
                            if tc_id in seen_tc_ids:
                                continue
                            seen_tc_ids.add(tc_id)
                            step_num += 1
                            tool_calls_count += 1
                            meta = tool_meta.get(tc_name, {"source": "builtin", "server_name": ""})
                            step_data = {
                                "step": step_num,
                                "action": "llm_call",
                                "name": tc_name,
                                "source": meta["source"],
                                "server_name": meta["server_name"],
                                "input": json.dumps(args, ensure_ascii=False),
                                "output": f"调用工具 {tc_name}",
                                "duration_ms": 0,
                                "ts": time.time(),
                            }
                            steps_out.append(step_data)
                            yield ("step", step_data)
                        # Non-streaming fake/sync models may return full content in update without message stream
                        if not full_answer:
                            txt = _extract_text(am)
                            if txt and not (getattr(am, "tool_calls", None) or []):
                                if not first_token_seen:
                                    first_token_seen = True
                                    ttft_ms = max(0, int((time.perf_counter() - run_start) * 1000))
                                full_answer += txt
                                yield ("token", txt)
                elif node_name == "tool_executor":
                    for tm in update.get("messages", []):
                        if not isinstance(tm, ToolMessage):
                            continue
                        tc_link = tm.tool_call_id or ""
                        recorded = next(
                            (s for s in reversed(step_sink) if s["tool_call_id"] == tc_link), None
                        )
                        args = recorded["args"] if recorded else tool_args_by_id.get(tc_link, {})
                        dur = recorded["duration_ms"] if recorded else 0
                        meta = tool_meta.get(
                            tm.name or "", {"source": "builtin", "server_name": ""}
                        )
                        step_num += 1
                        step_data = {
                            "step": step_num,
                            "action": "tool_execution",
                            "name": tm.name or "",
                            "source": meta["source"],
                            "server_name": meta["server_name"],
                            "input": json.dumps(args, ensure_ascii=False)
                            if isinstance(args, (dict, list))
                            else str(args),
                            "output": str(tm.content)[:500],
                            "duration_ms": dur,
                            "ts": time.time(),
                        }
                        steps_out.append(step_data)
                        yield ("step", step_data)
                    if captured_sources:
                        yield ("sources", list(captured_sources))

    latency_ms = max(0, int((time.perf_counter() - run_start) * 1000))
    total = total_tokens or (prompt_tokens + completion_tokens)
    yield (
        "_summary",
        {
            "answer": full_answer,
            "reasoning": full_reasoning,
            "sources": captured_sources,
            "steps": steps_out,
            "interrupted": interrupted,
            "usage": {
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": total,
                "ttft_ms": ttft_ms,
                "latency_ms": latency_ms,
                "tool_calls_count": tool_calls_count,
            },
        },
    )


async def stream_rag_turn(
    db: AsyncSession,
    *,
    query: str,
    cfg: dict[str, Any],
    allowed_kb_ids: list[str],
    memory_context: str,
    recent_history: list[dict[str, str]],
) -> AsyncGenerator[tuple[str, Any], None]:
    run_start = time.perf_counter()
    sources = await retrieval_service.retrieve(
        db, query=query, allowed_kb_ids=allowed_kb_ids, cfg=cfg
    )
    yield ("sources", sources)

    context = (
        "\n\n".join(
            f"[知识库: {s['kb_name']} | 文档: {s['source']} | 分数: {s['score']}]\n{s['content']}"
            for s in sources
        )
        if sources
        else "未在当前选中的知识库中检索到相关内容。"
    )
    sys_prompt = _build_system_prompt(cfg, memory_context) + f"\n\n参考资料：\n{context}"
    msgs: list[BaseMessage] = [SystemMessage(content=sys_prompt)]
    for h in recent_history:
        if h["role"] == "user":
            msgs.append(HumanMessage(content=h["content"]))
        elif h["role"] == "assistant":
            msgs.append(AIMessage(content=h["content"]))
    msgs.append(HumanMessage(content=query))

    llm = build_chat_model(cfg, streaming=True)
    full_answer = ""
    full_reasoning = ""
    first_token_seen = False
    ttft_ms = 0
    prompt_tokens = completion_tokens = total_tokens = 0

    async for chunk in llm.astream(msgs):
        reasoning = _extract_reasoning(chunk)
        if reasoning:
            full_reasoning += reasoning
            yield ("reasoning", reasoning)
        txt = _extract_text(chunk)
        if txt:
            if not first_token_seen:
                first_token_seen = True
                ttft_ms = max(0, int((time.perf_counter() - run_start) * 1000))
            full_answer += txt
            yield ("token", txt)
        um = getattr(chunk, "usage_metadata", None) or {}
        if isinstance(um, dict) and um:
            prompt_tokens = max(prompt_tokens, int(um.get("input_tokens") or 0))
            completion_tokens = max(completion_tokens, int(um.get("output_tokens") or 0))
            total_tokens = max(total_tokens, int(um.get("total_tokens") or 0))

    latency_ms = max(0, int((time.perf_counter() - run_start) * 1000))
    yield (
        "_summary",
        {
            "answer": full_answer,
            "reasoning": full_reasoning,
            "sources": sources,
            "steps": [],
            "interrupted": False,
            "usage": {
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": total_tokens or (prompt_tokens + completion_tokens),
                "ttft_ms": ttft_ms,
                "latency_ms": latency_ms,
                "tool_calls_count": 0,
            },
        },
    )


async def stream_agent_turn(
    db: AsyncSession,
    *,
    query: str,
    conversation_id: str,
    cfg: dict[str, Any],
    allowed_kb_ids: list[str],
    memory_context: str,
    recent_history: list[dict[str, str]],
    llm_override: Any | None = None,
    mcp_tools_override: list[LoadedMcpTool] | None = None,
) -> AsyncGenerator[tuple[str, Any], None]:
    run_start = time.perf_counter()
    captured_sources: list[dict[str, Any]] = []
    step_sink: list[dict[str, Any]] = []

    if mcp_tools_override is not None:
        builtin_tools = build_builtin_tools(
            cfg, allowed_kb_ids=allowed_kb_ids, captured_sources=captured_sources
        )
        mcp_tools = mcp_tools_override
    else:
        builtin_tools, mcp_tools = await _prepare_runtime(
            db, cfg, allowed_kb_ids=allowed_kb_ids, captured_sources=captured_sources
        )

    llm = llm_override or build_chat_model(cfg, streaming=True)
    max_rounds = int(cfg.get("max_tool_rounds") or 5)
    enable_hitl = bool(cfg.get("enable_hitl", True))
    use_cp = bool(cfg.get("enable_checkpointer", True))

    graph, tool_meta = build_agent_graph(
        llm=llm,
        builtin_tools=builtin_tools,
        mcp_tools=mcp_tools,
        max_rounds=max_rounds,
        enable_hitl=enable_hitl,
        use_checkpointer=use_cp,
        step_sink=step_sink,
    )

    sys_prompt = _build_system_prompt(cfg, memory_context)
    msgs: list[BaseMessage] = [SystemMessage(content=sys_prompt)]
    for h in recent_history:
        if h["role"] == "user":
            msgs.append(HumanMessage(content=h["content"]))
        elif h["role"] == "assistant":
            msgs.append(AIMessage(content=h["content"]))
    msgs.append(HumanMessage(content=query))

    run_config = {
        "configurable": {"thread_id": conversation_id},
        "recursion_limit": max(10, max_rounds * 4 + 4),
    }

    async for ev, data in _consume_graph_stream(
        graph,
        {"messages": msgs, "tool_rounds": 0, "last_approval_decision": None},
        config=run_config,
        tool_meta=tool_meta,
        captured_sources=captured_sources,
        step_sink=step_sink,
        run_start=run_start,
    ):
        yield (ev, data)


async def resume_agent_turn(
    db: AsyncSession,
    *,
    conversation_id: str,
    approved: bool,
    reason: str,
    cfg: dict[str, Any],
    allowed_kb_ids: list[str],
    llm_override: Any | None = None,
    mcp_tools_override: list[LoadedMcpTool] | None = None,
) -> AsyncGenerator[tuple[str, Any], None]:
    run_start = time.perf_counter()
    captured_sources: list[dict[str, Any]] = []
    step_sink: list[dict[str, Any]] = []

    if mcp_tools_override is not None:
        builtin_tools = build_builtin_tools(
            cfg, allowed_kb_ids=allowed_kb_ids, captured_sources=captured_sources
        )
        mcp_tools = mcp_tools_override
    else:
        builtin_tools, mcp_tools = await _prepare_runtime(
            db, cfg, allowed_kb_ids=allowed_kb_ids, captured_sources=captured_sources
        )

    llm = llm_override or build_chat_model(cfg, streaming=True)
    max_rounds = int(cfg.get("max_tool_rounds") or 5)
    enable_hitl = bool(cfg.get("enable_hitl", True))

    graph, tool_meta = build_agent_graph(
        llm=llm,
        builtin_tools=builtin_tools,
        mcp_tools=mcp_tools,
        max_rounds=max_rounds,
        enable_hitl=enable_hitl,
        use_checkpointer=True,
        step_sink=step_sink,
    )

    run_config = {
        "configurable": {"thread_id": conversation_id},
        "recursion_limit": max(10, max_rounds * 4 + 4),
    }

    async for ev, data in _consume_graph_stream(
        graph,
        Command(resume={"approved": approved, "reason": reason}),
        config=run_config,
        tool_meta=tool_meta,
        captured_sources=captured_sources,
        step_sink=step_sink,
        run_start=run_start,
    ):
        yield (ev, data)


async def run_simple_chat(
    db: AsyncSession,
    *,
    query: str,
    conversation_id: str,
    cfg: dict[str, Any],
    mode: str,
    allowed_kb_ids: list[str],
    memory_context: str,
    recent_history: list[dict[str, str]],
) -> dict[str, Any]:
    summary: dict[str, Any] = {"answer": "", "sources": [], "steps": [], "usage": {}}
    gen = (
        stream_rag_turn(
            db,
            query=query,
            cfg=cfg,
            allowed_kb_ids=allowed_kb_ids,
            memory_context=memory_context,
            recent_history=recent_history,
        )
        if mode == "rag"
        else stream_agent_turn(
            db,
            query=query,
            conversation_id=conversation_id,
            cfg=cfg,
            allowed_kb_ids=allowed_kb_ids,
            memory_context=memory_context,
            recent_history=recent_history,
        )
    )
    async for ev, data in gen:
        if ev == "_summary":
            summary = data
    return {
        "conversation_id": conversation_id,
        "answer": summary.get("answer", ""),
        "sources": summary.get("sources", []),
        "steps": summary.get("steps", []),
        "usage": summary.get("usage", {}),
    }
