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


def _build_human_message(
    query: str,
    attachment_context: str = "",
    attachment_images: list[dict[str, str]] | None = None,
) -> HumanMessage:
    text_content = (
        f"{query}\n\n以下是用户本次上传的对话附件（已自动解析，未存入知识库，请直接阅读并深入解读）：\n\n{attachment_context}"
        if attachment_context
        else query
    )
    valid_images = [img for img in (attachment_images or []) if img.get("url")]
    if valid_images:
        blocks: list[str | dict[str, Any]] = [{"type": "text", "text": text_content}]
        for img in valid_images:
            blocks.append({"type": "image_url", "image_url": {"url": img["url"]}})
        return HumanMessage(content=blocks)
    return HumanMessage(content=text_content)


def _build_system_prompt(
    cfg: dict[str, Any],
    memory_context: str,
    history_hint: str = "",
    *,
    has_attachments: bool = False,
) -> str:
    base = (
        str(cfg.get("prompt_system_message") or "").strip()
        or str(cfg.get("system_prompt") or "").strip()
        or "你是企业 AI 知识助手。优先依据知识库回答并标注引用来源，简洁准确。"
    )
    parts = [base]
    folder_prompt = str(cfg.get("folder_system_prompt") or "").strip()
    if folder_prompt:
        folder_name = str(cfg.get("folder_name") or "").strip()
        heading = (
            f"【当前对话文件夹「{folder_name}」专属指令】"
            if folder_name
            else "【当前对话文件夹专属指令】"
        )
        parts.append(f"{heading}\n{folder_prompt}")
    user_personalization = str(cfg.get("user_personalization_prompt") or "").strip()
    if user_personalization:
        parts.append(
            "【用户个性化回复偏好（在不违背企业规则与知识库事实的前提下遵循）】\n"
            f"{user_personalization}"
        )
    if has_attachments:
        parts.append(
            "用户上传了临时对话附件（文件或文件夹，不写入企业知识库）。"
            "请优先直接阅读并详细解析、解读这些附件内容，按文件名准确总结要点并回答问题；"
            "除非用户明确要求，否则无需优先检索企业知识库。"
        )
    if cfg.get("strict_citation"):
        parts.append(
            "【严格引用约束】你必须严格依据检索到的企业知识库片段作答并标注引用编号；"
            "若知识库中未检索到足够依据，请如实说明「当前知识库中暂未找到相关依据」，切勿自行编造。"
        )
    canvas_ctx = str(cfg.get("canvas_context") or "").strip()
    if canvas_ctx:
        parts.append(f"【当前协作文档画布内容（仅供参考）】\n{canvas_ctx[:12000]}")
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
    hitl_tool_names: set[str] | None = None,
    step_sink: list[dict[str, Any]] | None = None,
):
    """Compile an explicit LangGraph 1.x StateGraph with optional HITL approval gate."""
    tool_map: dict[str, BaseTool] = {}
    tool_meta: dict[str, dict[str, Any]] = {}
    all_tools: list[BaseTool] = []
    hitl_set = {str(x).strip() for x in (hitl_tool_names or set()) if str(x).strip()}

    for t in builtin_tools:
        tool_map[t.name] = t
        tool_meta[t.name] = {
            "source": "builtin",
            "server_id": "",
            "server_name": "",
            "original_name": t.name,
            "require_approval": t.name in hitl_set,
        }
        all_tools.append(t)
    for mt in mcp_tools:
        tool_map[mt.tool.name] = mt.tool
        orig_name = mt.original_name or mt.tool.name
        tool_meta[mt.tool.name] = {
            "source": "mcp",
            "server_id": mt.server_id,
            "server_name": mt.server_name,
            "original_name": orig_name,
            "require_approval": bool(mt.require_approval)
            or (mt.tool.name in hitl_set)
            or (orig_name in hitl_set),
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
            meta = tool_meta.get(name, {"source": "builtin", "server_id": "", "server_name": ""})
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
                        "server_id": meta.get("server_id", ""),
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
        allowed_server_ids = cfg.get("agent_mcp_ids") or None
        mcp_tools = await load_enabled_mcp_tools(
            servers,
            allowed_server_ids=(
                [str(x) for x in allowed_server_ids if x]
                if isinstance(allowed_server_ids, (list, set, tuple)) and allowed_server_ids
                else None
            ),
        )
        strict_tools = bool(cfg.get("agent_tools_strict"))
        raw_allowed = cfg.get("agent_allowed_tools")
        allowed_set = (
            {str(t).strip() for t in raw_allowed if str(t).strip()}
            if strict_tools and isinstance(raw_allowed, (list, set, tuple))
            else None
        )
        exclude_hitl = bool(cfg.get("exclude_hitl_tools"))
        hitl_set = {str(t).strip() for t in (cfg.get("agent_hitl_tools") or []) if str(t).strip()}
        filtered_mcp: list[LoadedMcpTool] = []
        for mt in mcp_tools:
            eff_name = mt.tool.name
            orig_name = mt.original_name or eff_name
            if allowed_set is not None and eff_name not in allowed_set and orig_name not in allowed_set:
                continue
            if exclude_hitl and (
                mt.require_approval or eff_name in hitl_set or orig_name in hitl_set
            ):
                continue
            filtered_mcp.append(mt)
        mcp_tools = filtered_mcp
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
    partial_sink: dict[str, Any] | None = None,
    thread_id: str = "",
) -> AsyncGenerator[tuple[str, Any], None]:
    """Yield (event_name, event_data) from LangGraph stream_mode=['messages', 'updates']."""
    step_num = 0
    seen_tc_ids: set[str] = set()
    tool_args_by_id: dict[str, Any] = {}
    first_token_seen = False
    thinking_status_sent = False
    ttft_ms = 0
    stream_prompt_tokens = 0
    stream_completion_tokens = 0
    stream_total_tokens = 0
    update_prompt_tokens = 0
    update_completion_tokens = 0
    update_total_tokens = 0
    tool_calls_count = 0
    full_answer = ""
    full_reasoning = ""
    steps_out: list[dict[str, Any]] = []
    interrupted = False
    pending_approval: dict[str, Any] | None = None

    def _sync_partial() -> None:
        if partial_sink is None:
            return
        pt = update_prompt_tokens or stream_prompt_tokens
        ct = update_completion_tokens or stream_completion_tokens
        tt = (update_total_tokens if update_prompt_tokens + update_completion_tokens > 0 else stream_total_tokens) or (pt + ct)
        partial_sink.update(
            {
                "answer": full_answer,
                "reasoning": full_reasoning,
                "sources": list(captured_sources),
                "steps": list(steps_out),
                "interrupted": interrupted,
                "pending_approval": pending_approval,
                "usage": {
                    "prompt_tokens": pt,
                    "completion_tokens": ct,
                    "total_tokens": tt,
                    "ttft_ms": ttft_ms,
                    "latency_ms": max(0, int((time.perf_counter() - run_start) * 1000)),
                    "tool_calls_count": tool_calls_count,
                },
            }
        )

    async for mode, chunk in graph.astream(
        graph_input, config=config, stream_mode=["messages", "updates"]
    ):
        if mode == "messages":
            msg, _metadata = chunk
            if isinstance(msg, AIMessage):
                reasoning = _extract_reasoning(msg)
                if reasoning:
                    if not thinking_status_sent:
                        thinking_status_sent = True
                        yield ("status", {"phase": "thinking", "label": "正在深度思考..."})
                    full_reasoning += reasoning
                    _sync_partial()
                    yield ("reasoning", reasoning)
                txt = _extract_text(msg)
                if txt:
                    if not first_token_seen:
                        first_token_seen = True
                        ttft_ms = max(0, int((time.perf_counter() - run_start) * 1000))
                        yield ("status", {"phase": "generating", "label": "正在生成回复..."})
                    full_answer += txt
                    _sync_partial()
                    yield ("token", txt)
                usage_meta = getattr(msg, "usage_metadata", None) or {}
                if isinstance(usage_meta, dict) and usage_meta:
                    stream_prompt_tokens = max(
                        stream_prompt_tokens, int(usage_meta.get("input_tokens") or 0)
                    )
                    stream_completion_tokens = max(
                        stream_completion_tokens, int(usage_meta.get("output_tokens") or 0)
                    )
                    stream_total_tokens = max(
                        stream_total_tokens, int(usage_meta.get("total_tokens") or 0)
                    )
                    _sync_partial()
        elif mode == "updates" and isinstance(chunk, dict):
            if "__interrupt__" in chunk:
                intr_tuple = chunk["__interrupt__"]
                if intr_tuple:
                    intr_obj = intr_tuple[0]
                    val = getattr(intr_obj, "value", intr_obj)
                    intr_id = getattr(intr_obj, "id", "") or str(uuid.uuid4())
                    interrupted = True
                    pending_approval = {
                        "interrupt_id": intr_id,
                        "thread_id": thread_id,
                        **(val if isinstance(val, dict) else {"value": val}),
                    }
                    _sync_partial()
                    yield ("approval_required", pending_approval)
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
                            update_prompt_tokens += int(usage_meta.get("input_tokens") or 0)
                            update_completion_tokens += int(usage_meta.get("output_tokens") or 0)
                            update_total_tokens += int(usage_meta.get("total_tokens") or 0)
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
                            elapsed_ms = max(0, int((time.perf_counter() - run_start) * 1000))
                            meta = tool_meta.get(
                                tc_name, {"source": "builtin", "server_id": "", "server_name": ""}
                            )
                            step_data = {
                                "step": step_num,
                                "action": "llm_call",
                                "name": tc_name,
                                "source": meta["source"],
                                "server_id": meta.get("server_id", ""),
                                "server_name": meta["server_name"],
                                "input": json.dumps(args, ensure_ascii=False),
                                "output": f"调用工具 {tc_name}",
                                "start_ms": elapsed_ms,
                                "duration_ms": 0,
                                "meta": f"{meta['source']} · 规划调用",
                                "ts": time.time(),
                            }
                            steps_out.append(step_data)
                            _sync_partial()
                            yield ("status", {"phase": "tool", "label": f"正在调用 {tc_name}..."})
                            yield ("step", step_data)
                        # Non-streaming fake/sync models may return full content in update without message stream
                        if not full_answer:
                            txt = _extract_text(am)
                            if txt and not (getattr(am, "tool_calls", None) or []):
                                if not first_token_seen:
                                    first_token_seen = True
                                    ttft_ms = max(0, int((time.perf_counter() - run_start) * 1000))
                                    yield ("status", {"phase": "generating", "label": "正在生成回复..."})
                                full_answer += txt
                                _sync_partial()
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
                        end_ms = max(0, int((time.perf_counter() - run_start) * 1000))
                        meta = tool_meta.get(
                            tm.name or "",
                            {"source": "builtin", "server_id": "", "server_name": ""},
                        )
                        step_num += 1
                        step_data = {
                            "step": step_num,
                            "action": "tool_execution",
                            "name": tm.name or "",
                            "source": meta["source"],
                            "server_id": meta.get("server_id", ""),
                            "server_name": meta["server_name"],
                            "input": json.dumps(args, ensure_ascii=False)
                            if isinstance(args, (dict, list))
                            else str(args),
                            "output": str(tm.content)[:500],
                            "start_ms": max(0, end_ms - dur),
                            "duration_ms": dur,
                            "meta": f"{meta['source']} · {dur}ms",
                            "ts": time.time(),
                        }
                        steps_out.append(step_data)
                        _sync_partial()
                        yield ("step", step_data)
                    if captured_sources:
                        _sync_partial()
                        yield ("sources", list(captured_sources))

    latency_ms = max(0, int((time.perf_counter() - run_start) * 1000))
    if update_prompt_tokens + update_completion_tokens > 0:
        prompt_tokens = update_prompt_tokens
        completion_tokens = update_completion_tokens
        total_tokens = update_total_tokens or (prompt_tokens + completion_tokens)
    else:
        prompt_tokens = stream_prompt_tokens
        completion_tokens = stream_completion_tokens
        total_tokens = stream_total_tokens or (prompt_tokens + completion_tokens)
    total = total_tokens or (prompt_tokens + completion_tokens)
    if full_answer:
        resp_start = ttft_ms if ttft_ms > 0 else 0
        steps_out.append(
            {
                "step": step_num + 1,
                "action": "llm_response",
                "name": "LLM 生成响应",
                "source": "llm",
                "server_name": "",
                "input": "",
                "output": f"输出 {len(full_answer)} 字符",
                "start_ms": resp_start,
                "duration_ms": max(1, latency_ms - resp_start),
                "meta": f"TTFT {ttft_ms}ms · {total} tok",
                "ts": time.time(),
            }
        )
    summary_payload = {
        "answer": full_answer,
        "reasoning": full_reasoning,
        "sources": captured_sources,
        "steps": steps_out,
        "interrupted": interrupted,
        "pending_approval": pending_approval,
        "usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": total,
            "ttft_ms": ttft_ms,
            "latency_ms": latency_ms,
            "tool_calls_count": tool_calls_count,
        },
    }
    if partial_sink is not None:
        partial_sink.update(summary_payload)
    yield ("_summary", summary_payload)


async def stream_rag_turn(
    db: AsyncSession,
    *,
    query: str,
    cfg: dict[str, Any],
    allowed_kb_ids: list[str],
    memory_context: str,
    recent_history: list[dict[str, str]],
    attachment_context: str = "",
    attachment_images: list[dict[str, str]] | None = None,
    attachment_sources: list[dict[str, Any]] | None = None,
    partial_sink: dict[str, Any] | None = None,
) -> AsyncGenerator[tuple[str, Any], None]:
    run_start = time.perf_counter()
    yield ("status", {"phase": "retrieving", "label": "正在检索企业知识库..."})
    ret_start = time.perf_counter()
    raw_kb_sources = await retrieval_service.retrieve(
        db,
        query=query,
        allowed_kb_ids=allowed_kb_ids,
        use_rerank=bool(cfg.get("use_rerank", True)),
        rrf_k=int(cfg.get("rrf_k") or 60) if cfg.get("rrf_k") else None,
        cfg=cfg,
    )
    kb_sources = [{**s, "source_type": s.get("source_type") or "kb"} for s in raw_kb_sources]
    ret_ms = max(0, int((time.perf_counter() - ret_start) * 1000))
    sources = [*(attachment_sources or []), *kb_sources]
    if partial_sink is not None:
        partial_sink["sources"] = list(sources)
    yield ("sources", sources)

    context = (
        "\n\n".join(
            f"[知识库: {s['kb_name']} | 文档: {s['source']} | 分数: {s['score']}]\n{s['content']}"
            for s in kb_sources
        )
        if kb_sources
        else "未在当前选中的知识库中检索到相关内容。"
    )
    has_attachments = bool(attachment_context or attachment_images)
    sys_prompt = (
        _build_system_prompt(cfg, memory_context, has_attachments=has_attachments)
        + f"\n\n参考资料：\n{context}"
    )
    msgs: list[BaseMessage] = [SystemMessage(content=sys_prompt)]
    for h in recent_history:
        if h["role"] == "user":
            msgs.append(HumanMessage(content=h["content"]))
        elif h["role"] == "assistant":
            msgs.append(AIMessage(content=h["content"]))
    msgs.append(
        _build_human_message(
            query,
            attachment_context=attachment_context,
            attachment_images=attachment_images,
        )
    )

    llm = build_chat_model(cfg, streaming=True)
    full_answer = ""
    full_reasoning = ""
    first_token_seen = False
    thinking_status_sent = False
    ttft_ms = 0
    prompt_tokens = completion_tokens = total_tokens = 0

    def _sync_rag_partial() -> None:
        if partial_sink is None:
            return
        total_t = total_tokens or (prompt_tokens + completion_tokens)
        partial_sink.update(
            {
                "answer": full_answer,
                "reasoning": full_reasoning,
                "sources": list(sources),
                "steps": [
                    {
                        "step": 1,
                        "action": "retrieval",
                        "name": "pgvector 混合检索",
                        "source": "retrieval",
                        "server_name": "",
                        "input": query[:200],
                        "output": f"命中 {len(kb_sources)} 条切片",
                        "start_ms": 0,
                        "duration_ms": ret_ms,
                        "meta": f"命中 {len(kb_sources)} 条切片",
                        "ts": time.time(),
                    }
                ],
                "interrupted": False,
                "usage": {
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": completion_tokens,
                    "total_tokens": total_t,
                    "ttft_ms": ttft_ms,
                    "latency_ms": max(0, int((time.perf_counter() - run_start) * 1000)),
                    "tool_calls_count": 0,
                },
            }
        )

    async for chunk in llm.astream(msgs):
        reasoning = _extract_reasoning(chunk)
        if reasoning:
            if not thinking_status_sent:
                thinking_status_sent = True
                yield ("status", {"phase": "thinking", "label": "正在深度思考..."})
            full_reasoning += reasoning
            _sync_rag_partial()
            yield ("reasoning", reasoning)
        txt = _extract_text(chunk)
        if txt:
            if not first_token_seen:
                first_token_seen = True
                ttft_ms = max(0, int((time.perf_counter() - run_start) * 1000))
                yield ("status", {"phase": "generating", "label": "正在整合引用生成回复..."})
            full_answer += txt
            _sync_rag_partial()
            yield ("token", txt)
        um = getattr(chunk, "usage_metadata", None) or {}
        if isinstance(um, dict) and um:
            prompt_tokens = max(prompt_tokens, int(um.get("input_tokens") or 0))
            completion_tokens = max(completion_tokens, int(um.get("output_tokens") or 0))
            total_tokens = max(total_tokens, int(um.get("total_tokens") or 0))
            _sync_rag_partial()

    latency_ms = max(0, int((time.perf_counter() - run_start) * 1000))
    total_tok = total_tokens or (prompt_tokens + completion_tokens)
    rag_steps: list[dict[str, Any]] = [
        {
            "step": 1,
            "action": "retrieval",
            "name": "pgvector 混合检索",
            "source": "retrieval",
            "server_name": "",
            "input": query[:200],
            "output": f"命中 {len(kb_sources)} 条切片",
            "start_ms": 0,
            "duration_ms": ret_ms,
            "meta": f"命中 {len(kb_sources)} 条切片",
            "ts": time.time(),
        },
        {
            "step": 2,
            "action": "llm_response",
            "name": "LLM 流式生成",
            "source": "llm",
            "server_name": "",
            "input": "",
            "output": f"输出 {len(full_answer)} 字符",
            "start_ms": ret_ms,
            "duration_ms": max(1, latency_ms - ret_ms),
            "meta": f"TTFT {ttft_ms}ms · {total_tok} tok",
            "ts": time.time(),
        },
    ]
    summary_payload = {
        "answer": full_answer,
        "reasoning": full_reasoning,
        "sources": sources,
        "steps": rag_steps,
        "interrupted": False,
        "usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": total_tok,
            "ttft_ms": ttft_ms,
            "latency_ms": latency_ms,
            "tool_calls_count": 0,
        },
    }
    if partial_sink is not None:
        partial_sink.update(summary_payload)
    yield ("_summary", summary_payload)


async def stream_agent_turn(
    db: AsyncSession,
    *,
    query: str,
    conversation_id: str,
    cfg: dict[str, Any],
    allowed_kb_ids: list[str],
    memory_context: str,
    recent_history: list[dict[str, str]],
    attachment_context: str = "",
    attachment_images: list[dict[str, str]] | None = None,
    attachment_sources: list[dict[str, Any]] | None = None,
    llm_override: Any | None = None,
    mcp_tools_override: list[LoadedMcpTool] | None = None,
    use_checkpointer_override: bool | None = None,
    enable_hitl_override: bool | None = None,
    thread_id: str | None = None,
    partial_sink: dict[str, Any] | None = None,
) -> AsyncGenerator[tuple[str, Any], None]:
    run_start = time.perf_counter()
    captured_sources: list[dict[str, Any]] = list(attachment_sources or [])
    step_sink: list[dict[str, Any]] = []
    effective_thread_id = (thread_id or "").strip() or conversation_id

    if captured_sources:
        yield ("sources", list(captured_sources))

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
    enable_hitl = (
        bool(enable_hitl_override)
        if enable_hitl_override is not None
        else bool(cfg.get("enable_hitl", True))
    )
    use_cp = (
        bool(use_checkpointer_override)
        if use_checkpointer_override is not None
        else bool(cfg.get("enable_checkpointer", True))
    )
    hitl_tool_names = {str(x).strip() for x in (cfg.get("agent_hitl_tools") or []) if str(x).strip()}

    graph, tool_meta = build_agent_graph(
        llm=llm,
        builtin_tools=builtin_tools,
        mcp_tools=mcp_tools,
        max_rounds=max_rounds,
        enable_hitl=enable_hitl,
        use_checkpointer=use_cp,
        hitl_tool_names=hitl_tool_names,
        step_sink=step_sink,
    )

    has_attachments = bool(attachment_context or attachment_images)
    sys_prompt = _build_system_prompt(cfg, memory_context, has_attachments=has_attachments)
    human_msg = _build_human_message(
        query,
        attachment_context=attachment_context,
        attachment_images=attachment_images,
    )

    run_config = {
        "configurable": {"thread_id": effective_thread_id},
        "recursion_limit": max(10, max_rounds * 4 + 4),
    }

    existing_msgs: list[BaseMessage] = []
    checkpoint_clean = False
    if use_cp:
        try:
            existing_state = await graph.aget_state(run_config)
            raw_msgs = (getattr(existing_state, "values", None) or {}).get("messages", [])
            if isinstance(raw_msgs, list) and raw_msgs:
                last_msg = raw_msgs[-1]
                has_unanswered_tc = bool(
                    isinstance(last_msg, AIMessage) and (getattr(last_msg, "tool_calls", None) or [])
                )
                if not has_unanswered_tc:
                    existing_msgs = raw_msgs
                    checkpoint_clean = True
        except Exception as exc:
            logger.debug("checkpointer_state_inspect_skipped", error=str(exc)[:120])

    if checkpoint_clean and existing_msgs:
        first_msg = existing_msgs[0]
        if isinstance(first_msg, SystemMessage) and getattr(first_msg, "id", None):
            msgs: list[BaseMessage] = [
                SystemMessage(id=first_msg.id, content=sys_prompt),
                human_msg,
            ]
        else:
            msgs = [human_msg]
    else:
        msgs = [SystemMessage(content=sys_prompt)]
        for h in recent_history:
            if h["role"] == "user":
                msgs.append(HumanMessage(content=h["content"]))
            elif h["role"] == "assistant":
                msgs.append(AIMessage(content=h["content"]))
        msgs.append(human_msg)

    async for ev, data in _consume_graph_stream(
        graph,
        {"messages": msgs, "tool_rounds": 0, "last_approval_decision": None},
        config=run_config,
        tool_meta=tool_meta,
        captured_sources=captured_sources,
        step_sink=step_sink,
        run_start=run_start,
        partial_sink=partial_sink,
        thread_id=effective_thread_id,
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
    thread_id: str | None = None,
    partial_sink: dict[str, Any] | None = None,
) -> AsyncGenerator[tuple[str, Any], None]:
    run_start = time.perf_counter()
    captured_sources: list[dict[str, Any]] = []
    step_sink: list[dict[str, Any]] = []
    effective_thread_id = (thread_id or "").strip() or conversation_id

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
    hitl_tool_names = {str(x).strip() for x in (cfg.get("agent_hitl_tools") or []) if str(x).strip()}

    graph, tool_meta = build_agent_graph(
        llm=llm,
        builtin_tools=builtin_tools,
        mcp_tools=mcp_tools,
        max_rounds=max_rounds,
        enable_hitl=enable_hitl,
        use_checkpointer=True,
        hitl_tool_names=hitl_tool_names,
        step_sink=step_sink,
    )

    run_config = {
        "configurable": {"thread_id": effective_thread_id},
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
        partial_sink=partial_sink,
        thread_id=effective_thread_id,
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
    attachment_context: str = "",
    attachment_images: list[dict[str, str]] | None = None,
    attachment_sources: list[dict[str, Any]] | None = None,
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
            attachment_context=attachment_context,
            attachment_images=attachment_images,
            attachment_sources=attachment_sources,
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
            attachment_context=attachment_context,
            attachment_images=attachment_images,
            attachment_sources=attachment_sources,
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
