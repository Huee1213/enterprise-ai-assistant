"""OpenAI-compatible /models and /chat/completions endpoints for direct external SDK integration."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncGenerator
from typing import Any

import structlog
from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import graph as agent_graph
from app.agent.llm_factory import build_chat_model
from app.api.deps import get_current_user
from app.core.database import AsyncSessionLocal, get_db
from app.core.exceptions import BadRequestError, NotFoundError
from app.models.platform import AgentProfile
from app.schemas import OpenAIChatCompletionRequest, OpenAIChatMessage
from app.services import (
    agent_service,
    api_key_service,
    audit_service,
    config_service,
    retrieval_service,
    usage_quota_service,
)

logger = structlog.get_logger(__name__)
router = APIRouter(prefix="/openai", tags=["OpenAI Compatible API"])


def _extract_text(content: str | list[dict[str, Any]] | None) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    parts: list[str] = []
    for item in content:
        if isinstance(item, dict) and item.get("type") == "text":
            txt = item.get("text")
            if isinstance(txt, str):
                parts.append(txt)
    return "\n".join(parts)


def _chunk_text(text: str, size: int = 24) -> list[str]:
    if not text:
        return []
    return [text[i : i + size] for i in range(0, len(text), size)]


def _extract_message_content(raw_content: Any) -> str:
    if isinstance(raw_content, str):
        return raw_content
    if isinstance(raw_content, list):
        out: list[str] = []
        for part in raw_content:
            if isinstance(part, str):
                out.append(part)
            elif isinstance(part, dict) and isinstance(part.get("text"), str):
                out.append(part["text"])
        return "".join(out)
    return str(raw_content or "")


def _build_lc_messages(
    messages: list[OpenAIChatMessage],
    *,
    extra_system: str = "",
) -> list[BaseMessage]:
    out: list[BaseMessage] = []
    if extra_system.strip():
        out.append(SystemMessage(content=extra_system.strip()))
    for m in messages:
        role = (m.role or "user").lower()
        txt = _extract_text(m.content)
        if role == "system":
            out.append(SystemMessage(content=txt))
        elif role == "assistant":
            out.append(AIMessage(content=txt))
        else:
            out.append(HumanMessage(content=txt))
    return out


def _estimate_tokens(text: str) -> int:
    return max(1, len(text) // 2) if text else 0


@router.get("/models")
async def list_openai_models(
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    cfg = await config_service.get_effective_config(db)
    default_model = str(cfg.get("llm_model") or "gpt-4o-mini").strip() or "gpt-4o-mini"
    now_ts = int(time.time())

    raw_models: list[dict[str, Any]] = [
        {
            "id": default_model,
            "object": "model",
            "created": now_ts,
            "owned_by": str(cfg.get("llm_provider") or "enterprise-ai"),
            "display_name": default_model,
            "type": "llm",
        }
    ]

    await agent_service.ensure_default_agent(db)
    profiles = (
        await db.execute(
            select(AgentProfile)
            .where(AgentProfile.status == "active")
            .order_by(AgentProfile.is_default.desc(), AgentProfile.created_at.asc())
        )
    ).scalars().all()
    for p in profiles:
        if not agent_service.can_user_access_agent(p, current_user):
            continue
        raw_models.append(
            {
                "id": f"agent:{p.id}",
                "object": "model",
                "created": int(p.created_at.timestamp()) if p.created_at else now_ts,
                "owned_by": "enterprise-agent",
                "display_name": p.name,
                "type": "agent",
                "base_model": p.model,
            }
        )

    allowlist = current_user.get("api_key_allowed_models")
    if isinstance(allowlist, list) and allowlist:
        allowed_set = {str(m).strip() for m in allowlist if str(m).strip()}
        if allowed_set:
            raw_models = [
                m
                for m in raw_models
                if m["id"] in allowed_set or m.get("base_model") in allowed_set
            ]

    return {"object": "list", "data": raw_models}


@router.post("/chat/completions")
async def openai_chat_completions(
    body: OpenAIChatCompletionRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not body.messages:
        raise BadRequestError("messages 不能为空", code="INVALID_REQUEST")

    user_id = current_user["user_id"]
    await usage_quota_service.enforce_all_quotas(db, current_user)

    cfg = await config_service.get_effective_config(db)
    default_model = str(cfg.get("llm_model") or "gpt-4o-mini").strip() or "gpt-4o-mini"
    requested_model = (body.model or "").strip() or default_model

    agent_profile: AgentProfile | None = None
    agent_id_for_log: str | None = None
    agent_name_for_log = ""
    effective_model = requested_model
    response_model = requested_model
    agent_system_prompt = ""
    runtime_cfg = dict(cfg)
    allowed_agent_kb_ids: list[str] = []

    if requested_model.startswith("agent:"):
        agent_id = requested_model[len("agent:") :].strip()
        agent_profile = (
            await db.execute(
                select(AgentProfile).where(
                    AgentProfile.id == agent_id, AgentProfile.status == "active"
                )
            )
        ).scalar_one_or_none()
        if agent_profile is None or not agent_service.can_user_access_agent(
            agent_profile, current_user
        ):
            raise NotFoundError(f"智能体 {agent_id} 不存在、已停用或无权访问", code="AGENT_NOT_FOUND")
        runtime_cfg, allowed_agent_kb_ids, agent_meta = (
            await agent_service.resolve_agent_runtime_config(
                db,
                cfg,
                agent_profile,
                current_user,
                requested_kb_ids=body.kb_ids or None,
                stateless_api=True,
            )
        )
        effective_model = str(runtime_cfg.get("llm_model") or default_model)
        response_model = f"agent:{agent_profile.id}"
        agent_id_for_log = agent_profile.id
        agent_name_for_log = str(agent_meta.get("agent_name") or agent_profile.name)
        agent_system_prompt = str(runtime_cfg.get("system_prompt") or "")
        api_key_service.ensure_api_key_model_allowed(
            current_user, requested_model, effective_model
        )
    else:
        api_key_service.ensure_api_key_model_allowed(current_user, requested_model)
        runtime_cfg["llm_model"] = effective_model

    if body.temperature is not None:
        runtime_cfg["llm_temperature"] = float(body.temperature)
    if body.max_tokens is not None:
        runtime_cfg["llm_max_tokens"] = int(body.max_tokens)

    # Extract latest user query for retrieval & telemetry preview
    last_user_query = ""
    history_msgs: list[dict[str, str]] = []
    last_user_idx = -1
    for idx, msg in enumerate(body.messages):
        if (msg.role or "").lower() == "user":
            last_user_idx = idx
            last_user_query = _extract_text(msg.content).strip()
    if not last_user_query:
        last_user_query = _extract_text(body.messages[-1].content).strip()
    for idx, msg in enumerate(body.messages):
        if idx == last_user_idx:
            continue
        role_l = (msg.role or "").lower()
        if role_l in ("user", "assistant"):
            history_msgs.append({"role": role_l, "content": _extract_text(msg.content)})

    has_live_llm = bool(str(runtime_cfg.get("llm_api_key") or "").strip()) or (
        str(runtime_cfg.get("llm_provider") or "").lower() == "ollama"
    )
    use_agent_loop = bool(
        agent_profile is not None
        and has_live_llm
        and body.mode != "direct"
        and (
            body.mode == "agent"
            or bool(runtime_cfg.get("agent_allowed_tools"))
            or bool(runtime_cfg.get("agent_mcp_ids"))
        )
    )

    # Optional RAG grounding when mode != "direct" and not running full agent tool loop
    sources_out: list[dict[str, Any]] = []
    rag_context = ""
    if body.mode != "direct" and last_user_query and not use_agent_loop:
        allowed_kb_ids = (
            allowed_agent_kb_ids
            if agent_profile is not None
            else await retrieval_service.get_allowed_kb_ids(
                db, current_user, body.kb_ids or None, admin_bypass=False
            )
        )
        if allowed_kb_ids:
            hits = await retrieval_service.retrieve(
                db,
                query=last_user_query,
                allowed_kb_ids=allowed_kb_ids,
                mode=(agent_profile.retrieval_mode if agent_profile else "keyword"),
                top_k=min(8, int(agent_profile.top_k if agent_profile else 4)),
                use_rerank=bool(agent_profile.use_rerank if agent_profile else False),
                rrf_k=int(agent_profile.rrf_k) if (agent_profile and agent_profile.rrf_k) else None,
                cfg=runtime_cfg,
            )
            sources_out = [
                {
                    "index": idx + 1,
                    "source": h["source"],
                    "kb_name": h.get("kb_name", ""),
                    "chunk_index": h.get("chunk_index", 0),
                    "score": round(float(h.get("score") or h.get("lex_score") or 0.0), 3),
                    "content": h["content"],
                }
                for idx, h in enumerate(hits)
            ]
            if sources_out:
                snippet_lines = [
                    f"[{s['index']}] {s['source']}: {s['content'][:300]}" for s in sources_out
                ]
                rag_context = "\n\n## 参考知识库切片\n" + "\n".join(snippet_lines)

    system_parts = [p for p in (agent_system_prompt.strip(), rag_context.strip()) if p]
    combined_system = "\n\n".join(system_parts)
    completion_id = f"chatcmpl-{uuid.uuid4().hex[:24]}"
    created_ts = int(time.time())
    lc_messages = _build_lc_messages(body.messages, extra_system=combined_system)

    def _build_offline_reply() -> str:
        if sources_out:
            top = sources_out[0]
            return (
                f"已通过企业知识库检索命中 {len(sources_out)} 条相关切片 [1]：\n\n"
                f"{top['content']}\n\n"
                f"来源：**{top['source']}**（切片 #{top['chunk_index']}）。"
            )
        return (
            f"已收到请求：「{last_user_query[:120]}」。当前未配置外部 LLM API Key，"
            "且知识库中未匹配到高相关切片，请在系统设置中配置模型密钥或上传知识库文档。"
        )

    if not body.stream:
        t0 = time.perf_counter()
        error_msg = ""
        answer = ""
        prompt_tokens = 0
        completion_tokens = 0
        tool_calls_count = 0
        extra_spans: list[dict[str, Any]] = []
        try:
            if use_agent_loop and agent_profile is not None:
                summary: dict[str, Any] = {}
                async for ev, data in agent_graph.stream_agent_turn(
                    db,
                    query=last_user_query,
                    conversation_id=f"openai:{completion_id}",
                    cfg=runtime_cfg,
                    allowed_kb_ids=allowed_agent_kb_ids,
                    memory_context="",
                    recent_history=history_msgs[-8:],
                    use_checkpointer_override=False,
                    enable_hitl_override=False,
                ):
                    if ev == "_summary":
                        summary = data
                answer = str(summary.get("answer") or "")
                raw_sources = summary.get("sources") or []
                sources_out = [
                    {
                        "index": idx + 1,
                        "source": h.get("source", ""),
                        "kb_name": h.get("kb_name", ""),
                        "chunk_index": h.get("chunk_index", 0),
                        "score": round(float(h.get("score") or h.get("lex_score") or 0.0), 3),
                        "content": h.get("content", ""),
                    }
                    for idx, h in enumerate(raw_sources)
                    if isinstance(h, dict)
                ]
                extra_spans = list(summary.get("steps") or [])
                u = summary.get("usage") or {}
                prompt_tokens = int(u.get("prompt_tokens") or 0)
                completion_tokens = int(u.get("completion_tokens") or 0)
                tool_calls_count = int(u.get("tool_calls_count") or 0)
            elif has_live_llm:
                llm = build_chat_model(runtime_cfg, streaming=False)
                resp = await llm.ainvoke(lc_messages)
                answer = _extract_message_content(resp.content)
                meta = getattr(resp, "usage_metadata", None) or {}
                prompt_tokens = int(meta.get("input_tokens") or 0)
                completion_tokens = int(meta.get("output_tokens") or 0)
            else:
                answer = _build_offline_reply()
        except Exception as exc:
            error_msg = str(exc)[:240]
            logger.warning("openai_compat_error", error=error_msg)
            raise
        latency_ms = int((time.perf_counter() - t0) * 1000)
        if not prompt_tokens:
            prompt_tokens = _estimate_tokens(combined_system + last_user_query)
        if not completion_tokens:
            completion_tokens = _estimate_tokens(answer)
        total_tokens = prompt_tokens + completion_tokens

        await audit_service.record_llm_usage(
            db,
            user_id=user_id,
            username=current_user.get("username", ""),
            conversation_id=None,
            agent_id=agent_id_for_log,
            prompt_id=None,
            api_key_id=current_user.get("api_key_id"),
            mode="openai",
            provider=str(runtime_cfg.get("llm_provider") or ""),
            model=effective_model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            ttft_ms=latency_ms,
            latency_ms=latency_ms,
            tool_calls_count=tool_calls_count,
            status="error" if error_msg else "ok",
            error_message=error_msg,
            query_preview=last_user_query[:280],
            response_preview=(answer or "")[:600],
            trace_detail={
                "endpoint": "/api/v1/openai/chat/completions",
                "requested_model": response_model,
                "agent_id": agent_id_for_log,
                "agent_name": agent_name_for_log,
                "mode": body.mode,
                "sources_count": len(sources_out),
                "sources": [
                    {
                        "source": s["source"],
                        "kb_name": s.get("kb_name", ""),
                        "chunk_index": s.get("chunk_index", 0),
                        "score": s.get("score", 0),
                        "content": str(s.get("content") or "")[:220],
                    }
                    for s in sources_out
                ],
                "spans": extra_spans
                if extra_spans
                else [
                    *(
                        [
                            {
                                "step": 1,
                                "action": "retrieval",
                                "name": "知识库上下文检索",
                                "source": "retrieval",
                                "input": last_user_query[:200],
                                "output": f"命中 {len(sources_out)} 条切片",
                                "start_ms": 0,
                                "duration_ms": 0,
                                "meta": f"命中 {len(sources_out)} 条切片",
                            }
                        ]
                        if sources_out
                        else []
                    ),
                    {
                        "step": 2 if sources_out else 1,
                        "action": "llm_response",
                        "name": f"OpenAI 兼容推理 · {effective_model}",
                        "source": "llm",
                        "input": last_user_query[:200],
                        "output": (answer or "")[:400],
                        "start_ms": 0,
                        "duration_ms": max(1, latency_ms),
                        "meta": f"{total_tokens} tok",
                    },
                ],
            },
        )

        payload: dict[str, Any] = {
            "id": completion_id,
            "object": "chat.completion",
            "created": created_ts,
            "model": response_model,
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": answer},
                    "finish_reason": "stop",
                }
            ],
            "usage": {
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": total_tokens,
            },
        }
        if body.include_sources:
            payload["sources"] = sources_out
        return payload

    # Streaming SSE response (OpenAI chat.completion.chunk protocol)
    include_usage = bool((body.stream_options or {}).get("include_usage", True))

    async def _stream_gen() -> AsyncGenerator[str, None]:
        nonlocal sources_out
        t0 = time.perf_counter()
        ttft_ms = 0
        answer_parts: list[str] = []
        prompt_tokens = 0
        completion_tokens = 0
        tool_calls_count = 0
        extra_spans: list[dict[str, Any]] = []
        error_msg = ""

        role_chunk = {
            "id": completion_id,
            "object": "chat.completion.chunk",
            "created": created_ts,
            "model": response_model,
            "choices": [
                {
                    "index": 0,
                    "delta": {"role": "assistant", "content": ""},
                    "finish_reason": None,
                }
            ],
        }
        yield f"data: {json.dumps(role_chunk, ensure_ascii=False)}\n\n"

        try:
            if use_agent_loop and agent_profile is not None:
                async with AsyncSessionLocal() as stream_db:
                    summary: dict[str, Any] = {}
                    async for ev, ev_data in agent_graph.stream_agent_turn(
                        stream_db,
                        query=last_user_query,
                        conversation_id=f"openai:{completion_id}",
                        cfg=runtime_cfg,
                        allowed_kb_ids=allowed_agent_kb_ids,
                        memory_context="",
                        recent_history=history_msgs[-8:],
                        use_checkpointer_override=False,
                        enable_hitl_override=False,
                    ):
                        if ev == "token":
                            piece = str(ev_data or "")
                            if piece:
                                if not ttft_ms:
                                    ttft_ms = int((time.perf_counter() - t0) * 1000)
                                answer_parts.append(piece)
                                data = {
                                    "id": completion_id,
                                    "object": "chat.completion.chunk",
                                    "created": created_ts,
                                    "model": response_model,
                                    "choices": [
                                        {
                                            "index": 0,
                                            "delta": {"content": piece},
                                            "finish_reason": None,
                                        }
                                    ],
                                }
                                yield f"data: {json.dumps(data, ensure_ascii=False)}\n\n"
                        elif ev == "_summary":
                            summary = ev_data
                    raw_sources = summary.get("sources") or []
                    if raw_sources:
                        sources_out = [
                            {
                                "index": idx + 1,
                                "source": h.get("source", ""),
                                "kb_name": h.get("kb_name", ""),
                                "chunk_index": h.get("chunk_index", 0),
                                "score": round(
                                    float(h.get("score") or h.get("lex_score") or 0.0), 3
                                ),
                                "content": h.get("content", ""),
                            }
                            for idx, h in enumerate(raw_sources)
                            if isinstance(h, dict)
                        ]
                    extra_spans = list(summary.get("steps") or [])
                    u = summary.get("usage") or {}
                    prompt_tokens = int(u.get("prompt_tokens") or 0)
                    completion_tokens = int(u.get("completion_tokens") or 0)
                    tool_calls_count = int(u.get("tool_calls_count") or 0)
            elif has_live_llm:
                llm = build_chat_model(runtime_cfg, streaming=True)
                async for chunk in llm.astream(lc_messages):
                    piece = _extract_message_content(chunk.content)
                    if piece:
                        if not ttft_ms:
                            ttft_ms = int((time.perf_counter() - t0) * 1000)
                        answer_parts.append(piece)
                        data = {
                            "id": completion_id,
                            "object": "chat.completion.chunk",
                            "created": created_ts,
                            "model": response_model,
                            "choices": [
                                {
                                    "index": 0,
                                    "delta": {"content": piece},
                                    "finish_reason": None,
                                }
                            ],
                        }
                        yield f"data: {json.dumps(data, ensure_ascii=False)}\n\n"
                    usage_meta = getattr(chunk, "usage_metadata", None) or {}
                    if usage_meta:
                        prompt_tokens = int(usage_meta.get("input_tokens") or prompt_tokens)
                        completion_tokens = int(
                            usage_meta.get("output_tokens") or completion_tokens
                        )
            else:
                offline_reply = _build_offline_reply()
                ttft_ms = max(1, int((time.perf_counter() - t0) * 1000))
                for piece in _chunk_text(offline_reply, 24):
                    answer_parts.append(piece)
                    data = {
                        "id": completion_id,
                        "object": "chat.completion.chunk",
                        "created": created_ts,
                        "model": response_model,
                        "choices": [
                            {
                                "index": 0,
                                "delta": {"content": piece},
                                "finish_reason": None,
                            }
                        ],
                    }
                    yield f"data: {json.dumps(data, ensure_ascii=False)}\n\n"
        except Exception as exc:
            error_msg = str(exc)[:240]
            logger.warning("openai_compat_stream_error", error=error_msg)
            err_payload = {"error": {"message": error_msg, "type": "server_error"}}
            yield f"data: {json.dumps(err_payload, ensure_ascii=False)}\n\n"

        full_answer = "".join(answer_parts)
        latency_ms = int((time.perf_counter() - t0) * 1000)
        if not prompt_tokens:
            prompt_tokens = _estimate_tokens(combined_system + last_user_query)
        if not completion_tokens:
            completion_tokens = _estimate_tokens(full_answer)
        total_tokens = prompt_tokens + completion_tokens

        end_chunk: dict[str, Any] = {
            "id": completion_id,
            "object": "chat.completion.chunk",
            "created": created_ts,
            "model": response_model,
            "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
        }
        if body.include_sources:
            end_chunk["sources"] = sources_out
        yield f"data: {json.dumps(end_chunk, ensure_ascii=False)}\n\n"

        if include_usage:
            usage_chunk = {
                "id": completion_id,
                "object": "chat.completion.chunk",
                "created": created_ts,
                "model": response_model,
                "choices": [],
                "usage": {
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": completion_tokens,
                    "total_tokens": total_tokens,
                },
            }
            yield f"data: {json.dumps(usage_chunk, ensure_ascii=False)}\n\n"

        yield "data: [DONE]\n\n"

        async with AsyncSessionLocal() as log_db:
            await audit_service.record_llm_usage(
                log_db,
                user_id=user_id,
                username=current_user.get("username", ""),
                conversation_id=None,
                agent_id=agent_id_for_log,
                prompt_id=None,
                api_key_id=current_user.get("api_key_id"),
                mode="openai",
                provider=str(runtime_cfg.get("llm_provider") or ""),
                model=effective_model,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=total_tokens,
                ttft_ms=ttft_ms,
                latency_ms=latency_ms,
                tool_calls_count=tool_calls_count,
                status="error" if error_msg else "ok",
                error_message=error_msg,
                query_preview=last_user_query[:280],
                response_preview=(full_answer or "")[:600],
                trace_detail={
                    "endpoint": "/api/v1/openai/chat/completions",
                    "requested_model": response_model,
                    "agent_id": agent_id_for_log,
                    "agent_name": agent_name_for_log,
                    "mode": body.mode,
                    "stream": True,
                    "sources_count": len(sources_out),
                    "sources": [
                        {
                            "source": s["source"],
                            "kb_name": s.get("kb_name", ""),
                            "chunk_index": s.get("chunk_index", 0),
                            "score": s.get("score", 0),
                            "content": str(s.get("content") or "")[:220],
                        }
                        for s in sources_out
                    ],
                    "spans": extra_spans
                    if extra_spans
                    else [
                        *(
                            [
                                {
                                    "step": 1,
                                    "action": "retrieval",
                                    "name": "知识库上下文检索",
                                    "source": "retrieval",
                                    "input": last_user_query[:200],
                                    "output": f"命中 {len(sources_out)} 条切片",
                                    "start_ms": 0,
                                    "duration_ms": 0,
                                    "meta": f"命中 {len(sources_out)} 条切片",
                                }
                            ]
                            if sources_out
                            else []
                        ),
                        {
                            "step": 2 if sources_out else 1,
                            "action": "llm_response",
                            "name": f"OpenAI 兼容流式推理 · {effective_model}",
                            "source": "llm",
                            "input": last_user_query[:200],
                            "output": (full_answer or "")[:400],
                            "start_ms": 0,
                            "duration_ms": max(1, latency_ms),
                            "meta": f"TTFT {ttft_ms}ms · {total_tokens} tok",
                        },
                    ],
                },
            )

    return StreamingResponse(
        _stream_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
