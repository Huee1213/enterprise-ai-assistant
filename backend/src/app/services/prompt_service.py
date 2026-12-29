"""Prompt templates, versioning, AI generation/optimization, and Playground/Compare streaming."""

from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from collections.abc import AsyncGenerator
from typing import Any

import structlog
from langchain_core.messages import HumanMessage, SystemMessage
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.llm_factory import build_chat_model
from app.core.database import AsyncSessionLocal
from app.core.exceptions import NotFoundError
from app.models.platform import PromptTemplate, PromptVersion
from app.services import audit_service, config_service, retrieval_service

logger = structlog.get_logger(__name__)

_VAR_PATTERN = re.compile(r"\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}")

DEFAULT_MODEL_CONFIG: dict[str, Any] = {
    "model": "gpt-4.1",
    "format": "text",
    "tool_choice": "auto",
    "temperature": 0.7,
    "max_tokens": 2048,
    "top_p": 1.0,
    "store": True,
}


def extract_variables(text: str) -> list[str]:
    seen: list[str] = []
    for match in _VAR_PATTERN.finditer(text or ""):
        name = match.group(1)
        if name not in seen:
            seen.append(name)
    return seen


def render_template(text: str, values: dict[str, Any]) -> str:
    def _replace(match: re.Match[str]) -> str:
        key = match.group(1)
        val = values.get(key)
        return str(val) if val is not None and str(val) != "" else match.group(0)

    return _VAR_PATTERN.sub(_replace, text or "")


def _serialize_version(v: PromptVersion) -> dict[str, Any]:
    return {
        "id": v.id,
        "version": v.version,
        "status": v.status,
        "author": v.author_name,
        "note": v.note,
        "system_message": v.system_message,
        "variables": v.variables if isinstance(v.variables, list) else [],
        "model_config": v.model_cfg if isinstance(v.model_cfg, dict) else {},
        "tools": v.tools if isinstance(v.tools, list) else [],
        "saved_at": v.created_at.isoformat() if v.created_at else "",
    }


def _serialize_prompt(p: PromptTemplate, versions: list[PromptVersion] | None = None) -> dict[str, Any]:
    return {
        "id": p.id,
        "name": p.name,
        "category": p.category,
        "description": p.description,
        "owner_id": p.owner_id,
        "author": p.author_name,
        "visibility": p.visibility,
        "status": p.status,
        "current_version": p.current_version,
        "system_message": p.system_message,
        "variables": p.variables if isinstance(p.variables, list) else [],
        "variable_values": p.variable_values if isinstance(p.variable_values, dict) else {},
        "model_config": {**DEFAULT_MODEL_CONFIG, **(p.model_cfg if isinstance(p.model_cfg, dict) else {})},
        "tools": p.tools if isinstance(p.tools, list) else [],
        "updated_at": p.updated_at.isoformat() if p.updated_at else "",
        "created_at": p.created_at.isoformat() if p.created_at else "",
        "versions": [_serialize_version(v) for v in (versions or [])],
    }


def _llm_configured(cfg: dict[str, Any]) -> bool:
    provider = str(cfg.get("llm_provider") or "").lower()
    if provider == "ollama":
        return True
    return bool(str(cfg.get("llm_api_key") or "").strip())


async def _fetch_versions(db: AsyncSession, prompt_id: str) -> list[PromptVersion]:
    return list(
        (
            await db.execute(
                select(PromptVersion)
                .where(PromptVersion.prompt_id == prompt_id)
                .order_by(PromptVersion.version.desc())
            )
        ).scalars().all()
    )


async def list_prompts(db: AsyncSession) -> list[dict[str, Any]]:
    rows = (
        await db.execute(select(PromptTemplate).order_by(desc(PromptTemplate.updated_at)))
    ).scalars().all()
    result: list[dict[str, Any]] = []
    for p in rows:
        versions = await _fetch_versions(db, p.id)
        result.append(_serialize_prompt(p, versions))
    return result


async def get_prompt(db: AsyncSession, prompt_id: str) -> dict[str, Any]:
    p = (
        await db.execute(select(PromptTemplate).where(PromptTemplate.id == prompt_id))
    ).scalar_one_or_none()
    if not p:
        raise NotFoundError("提示词模板不存在")
    versions = await _fetch_versions(db, p.id)
    return _serialize_prompt(p, versions)


def resolve_default_model(cfg: dict[str, Any]) -> str:
    return str(cfg.get("llm_model") or "gpt-4.1").strip() or "gpt-4.1"


def resolve_compare_model_b(cfg: dict[str, Any], model_a: str) -> str:
    provider = str(cfg.get("llm_provider") or "").lower().strip()
    api_base = str(cfg.get("llm_api_base") or "").lower().strip()
    if provider == "openrouter" or "openrouter.ai" in api_base:
        return (
            "google/gemini-2.5-flash-lite"
            if model_a == "openai/gpt-4o-mini"
            else "openai/gpt-4o-mini"
        )
    return "claude-sonnet-4.5"


def _extract_chunk_text(chunk: Any) -> str:
    content = getattr(chunk, "content", "")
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


async def create_prompt(
    db: AsyncSession,
    *,
    data: dict[str, Any],
    user: dict[str, Any],
) -> dict[str, Any]:
    sys_msg = str(data.get("system_message") or "")
    vars_list = list(data.get("variables") or [])
    for detected in extract_variables(sys_msg):
        if detected not in vars_list:
            vars_list.append(detected)
    var_values = dict(data.get("variable_values") or {})
    for v in vars_list:
        var_values.setdefault(v, "")
    raw_mc = dict(data.get("model_config") or data.get("model_config_data") or {})
    if not raw_mc.get("model"):
        cfg = await config_service.get_effective_config(db)
        raw_mc["model"] = resolve_default_model(cfg)
    model_cfg = {**DEFAULT_MODEL_CONFIG, **raw_mc}

    p = PromptTemplate(
        id=str(uuid.uuid4()),
        name=str(data.get("name") or "新建提示词").strip()[:160],
        category=str(data.get("category") or "自定义")[:60],
        description=str(data.get("description") or ""),
        owner_id=user.get("user_id"),
        author_name=user.get("display_name") or user.get("username") or "",
        visibility=str(data.get("visibility") or "workspace"),
        status="draft",
        current_version=0,
        system_message=sys_msg,
        variables=vars_list,
        variable_values=var_values,
        model_cfg=model_cfg,
        tools=list(data.get("tools") or []),
    )
    db.add(p)
    await db.commit()
    await db.refresh(p)
    return _serialize_prompt(p, [])


async def update_prompt(
    db: AsyncSession,
    prompt_id: str,
    updates: dict[str, Any],
) -> dict[str, Any]:
    p = (
        await db.execute(select(PromptTemplate).where(PromptTemplate.id == prompt_id))
    ).scalar_one_or_none()
    if not p:
        raise NotFoundError("提示词模板不存在")
    if updates.get("name") is not None:
        p.name = str(updates["name"]).strip()[:160]
    if updates.get("category") is not None:
        p.category = str(updates["category"])[:60]
    if updates.get("description") is not None:
        p.description = str(updates["description"])
    if updates.get("visibility") is not None:
        p.visibility = str(updates["visibility"])
    if updates.get("system_message") is not None:
        p.system_message = str(updates["system_message"])
        existing_vars = list(p.variables or [])
        for detected in extract_variables(p.system_message):
            if detected not in existing_vars:
                existing_vars.append(detected)
        p.variables = existing_vars
    if updates.get("variables") is not None:
        p.variables = list(updates["variables"])
    if updates.get("variable_values") is not None:
        p.variable_values = dict(updates["variable_values"])
    if updates.get("model_config") is not None or updates.get("model_config_data") is not None:
        patch_mc = updates.get("model_config") or updates.get("model_config_data") or {}
        p.model_cfg = {**DEFAULT_MODEL_CONFIG, **(p.model_cfg or {}), **patch_mc}
    if updates.get("tools") is not None:
        p.tools = list(updates["tools"])

    await db.commit()
    await db.refresh(p)
    versions = await _fetch_versions(db, p.id)
    return _serialize_prompt(p, versions)


async def delete_prompt(db: AsyncSession, prompt_id: str) -> None:
    p = (
        await db.execute(select(PromptTemplate).where(PromptTemplate.id == prompt_id))
    ).scalar_one_or_none()
    if not p:
        raise NotFoundError("提示词模板不存在")
    await db.delete(p)
    await db.commit()


async def publish_prompt(
    db: AsyncSession,
    prompt_id: str,
    *,
    note: str,
    user: dict[str, Any],
) -> dict[str, Any]:
    p = (
        await db.execute(select(PromptTemplate).where(PromptTemplate.id == prompt_id))
    ).scalar_one_or_none()
    if not p:
        raise NotFoundError("提示词模板不存在")
    next_ver = int(p.current_version or 0) + 1
    ver = PromptVersion(
        prompt_id=p.id,
        version=next_ver,
        status="published",
        author_name=user.get("display_name") or user.get("username") or "",
        note=(note or f"发布版本 v{next_ver}")[:240],
        system_message=p.system_message,
        variables=list(p.variables or []),
        model_cfg=dict(p.model_cfg or DEFAULT_MODEL_CONFIG),
        tools=list(p.tools or []),
    )
    db.add(ver)
    p.current_version = next_ver
    p.status = "published"
    await db.commit()
    await db.refresh(p)
    versions = await _fetch_versions(db, p.id)
    return _serialize_prompt(p, versions)


async def generate_prompt_draft(
    db: AsyncSession,
    *,
    idea: str,
    user: dict[str, Any],
) -> dict[str, Any]:
    clean_idea = idea.strip()
    cfg = await config_service.get_effective_config(db)
    name = clean_idea[:18] + ("…" if len(clean_idea) > 18 else "")
    description = f"基于需求「{clean_idea[:60]}」生成的提示词草稿"
    system_message = (
        "你是一位企业级领域专家助手。"
        "你的任务是根据输入背景「{{context_summary}}」，达成目标「{{target_goal}}」。\n\n"
        "## 工作流程\n"
        "1. 先分析关键约束、前置假设与潜在风险。\n"
        "2. 如涉及内部制度或技术规范，优先检索企业知识库并标注引用出处。\n"
        "3. 遇到信息缺口时明确列出待澄清问题，严禁编造数据。\n\n"
        "## 输出格式\n"
        "请采用「{{output_style}}」结构化输出，确保可直接用于评审或发送。"
    )
    variables = ["context_summary", "target_goal", "output_style"]
    variable_values = {
        "context_summary": clean_idea,
        "target_goal": "输出准确、带引用依据且可直接落地的结论",
        "output_style": "结构化 Markdown 列表 + 结论表",
    }

    if _llm_configured(cfg):
        try:
            llm = build_chat_model(cfg, streaming=False)
            resp = await llm.ainvoke(
                [
                    SystemMessage(
                        content=(
                            "你是 Prompt 工程专家。根据用户需求生成 JSON 对象，字段包含："
                            "name (<=20字), description (<=60字), system_message (含 {{变量名}} 占位符), "
                            "variables (字符串数组)。只输出合法 JSON。"
                        )
                    ),
                    HumanMessage(content=clean_idea),
                ]
            )
            raw = str(getattr(resp, "content", "") or "").strip()
            if raw.startswith("```"):
                raw = re.sub(r"^```(?:json)?|```$", "", raw, flags=re.MULTILINE).strip()
            parsed = json.loads(raw)
            if isinstance(parsed, dict) and parsed.get("system_message"):
                name = str(parsed.get("name") or name)[:160]
                description = str(parsed.get("description") or description)
                system_message = str(parsed["system_message"])
                variables = list(parsed.get("variables") or extract_variables(system_message))
                variable_values = {v: "" for v in variables}
        except Exception as exc:
            logger.warning("prompt_generate_llm_fallback", error=str(exc)[:180])

    return await create_prompt(
        db,
        data={
            "name": name,
            "category": "AI 生成",
            "description": description,
            "system_message": system_message,
            "variables": variables,
            "variable_values": variable_values,
            "model_config": {**DEFAULT_MODEL_CONFIG, "model": str(cfg.get("llm_model") or "gpt-4.1")},
            "tools": [{"id": "tool-kb-all", "type": "kb", "name": "企业知识库检索", "description": "Hybrid 混合检索"}],
        },
        user=user,
    )


async def optimize_prompt(db: AsyncSession, prompt_id: str) -> dict[str, Any]:
    p = (
        await db.execute(select(PromptTemplate).where(PromptTemplate.id == prompt_id))
    ).scalar_one_or_none()
    if not p:
        raise NotFoundError("提示词模板不存在")

    cfg = await config_service.get_effective_config(db)
    base_msg = p.system_message or ""
    suggestions: list[str] = []
    additions: list[str] = []

    if "严禁编造" not in base_msg and "不要编造" not in base_msg:
        suggestions.append("补充事实性护栏，禁止编造未在知识库或上下文中出现的数值与条款。")
        additions.append("- 严禁编造未在上下文或知识库中出现的数字与条款。")
    if "引用" not in base_msg and "出处" not in base_msg:
        suggestions.append("要求关键结论附带来源文档名或章节编号，提升可核验性。")
        additions.append("- 涉及内部事实或制度结论时，须标注引用文档名称与章节位置。")
    if p.variables and "变量" not in base_msg:
        suggestions.append("增加动态变量覆盖自检，避免遗漏已声明的变量上下文。")
        additions.append("- 输出前自检是否已完整利用所有已提供的变量上下文。")

    if not suggestions:
        suggestions.append("当前提示词结构完整，可进一步结合评测集做回归验证。")

    optimized = (
        f"{base_msg.rstrip()}\n\n## 事实性与边界约束\n" + "\n".join(additions)
        if additions
        else base_msg
    )
    diff_preview = "\n".join(f"+ {line}" for line in ["## 事实性与边界约束", *additions]) if additions else "（无需追加条款）"

    if _llm_configured(cfg):
        try:
            llm = build_chat_model(cfg, streaming=False)
            resp = await llm.ainvoke(
                [
                    SystemMessage(
                        content="你是资深 Prompt 优化师。给出 JSON：{suggestions: string[], optimized_system_message: string}。"
                    ),
                    HumanMessage(content=f"原始 Prompt:\n{base_msg}\n\n已声明变量: {p.variables}"),
                ]
            )
            raw = str(getattr(resp, "content", "") or "").strip()
            if raw.startswith("```"):
                raw = re.sub(r"^```(?:json)?|```$", "", raw, flags=re.MULTILINE).strip()
            parsed = json.loads(raw)
            if isinstance(parsed, dict) and parsed.get("optimized_system_message"):
                suggestions = [str(s) for s in (parsed.get("suggestions") or suggestions)]
                optimized = str(parsed["optimized_system_message"])
                diff_preview = f"建议改写为 {len(optimized)} 字符的新版本（点击应用覆盖编辑器）。"
        except Exception as exc:
            logger.warning("prompt_optimize_llm_fallback", error=str(exc)[:180])

    return {
        "prompt_id": p.id,
        "suggestions": suggestions,
        "diff_preview": diff_preview,
        "optimized_system_message": optimized,
    }


def _sse(event: str, data: Any) -> str:
    return f"data: {json.dumps({'event': event, 'data': data}, ensure_ascii=False)}\n\n"


async def _run_single_model_text(
    *,
    model_name: str,
    rendered_system: str,
    message: str,
    cfg: dict[str, Any],
    context_note: str = "",
    temperature: float | None = None,
    max_tokens: int | None = None,
) -> AsyncGenerator[tuple[str, Any], None]:
    t0 = time.perf_counter()
    if _llm_configured(cfg):
        run_cfg = {**cfg, "llm_model": model_name or cfg.get("llm_model")}
        if temperature is not None:
            run_cfg["llm_temperature"] = float(temperature)
        if max_tokens is not None and int(max_tokens) > 0:
            run_cfg["llm_max_tokens"] = int(max_tokens)
        llm = build_chat_model(run_cfg, streaming=True)
        msgs = [SystemMessage(content=rendered_system + context_note), HumanMessage(content=message)]
        full = ""
        ttft = 0
        prompt_tokens = 0
        completion_tokens = 0
        async for chunk in llm.astream(msgs):
            delta = _extract_chunk_text(chunk)
            if delta:
                if ttft == 0:
                    ttft = int((time.perf_counter() - t0) * 1000)
                full += delta
                yield ("token", delta)
            um = getattr(chunk, "usage_metadata", None) or {}
            if isinstance(um, dict) and um:
                prompt_tokens = max(prompt_tokens, int(um.get("input_tokens") or 0))
                completion_tokens = max(completion_tokens, int(um.get("output_tokens") or 0))
        latency = int((time.perf_counter() - t0) * 1000)
        yield (
            "meta",
            {
                "model": run_cfg["llm_model"],
                "latency_ms": latency,
                "ttft_ms": ttft or latency,
                "prompt_tokens": prompt_tokens or max(1, len(rendered_system + message) // 3),
                "completion_tokens": completion_tokens or max(1, len(full) // 3),
                "text": full,
            },
        )
        return

    # Deterministic offline fallback when no LLM API key is configured (dev/test environments)
    sample = (
        f"### 模拟响应（{model_name} · 未配置外部 LLM Key）\n\n"
        f"已成功渲染 System Prompt（共 {len(rendered_system)} 字符）并代入变量。"
        f"\n\n针对测试输入「{message[:120]}」：\n"
        "1. 建议将核心结论前置，并在关键数值后附文档章节出处。\n"
        "2. 当前为离线回退模式，在「智能体配置」填入 LLM API Key 后即可切换真实模型流式响应。"
    )
    for idx in range(0, len(sample), 18):
        yield ("token", sample[idx : idx + 18])
        await asyncio.sleep(0.01)
    latency = max(12, int((time.perf_counter() - t0) * 1000))
    yield (
        "meta",
        {
            "model": model_name,
            "latency_ms": latency,
            "ttft_ms": max(5, latency // 3),
            "prompt_tokens": max(1, len(rendered_system + message) // 3),
            "completion_tokens": max(1, len(sample) // 3),
            "text": sample,
        },
    )


async def stream_prompt_playground(
    db: AsyncSession,
    *,
    prompt_id: str,
    user: dict[str, Any],
    message: str,
    variable_values: dict[str, Any],
    model_override: str | None = None,
    kb_ids: list[str] | None = None,
) -> AsyncGenerator[str, None]:
    p = (
        await db.execute(select(PromptTemplate).where(PromptTemplate.id == prompt_id))
    ).scalar_one_or_none()
    if not p:
        raise NotFoundError("提示词模板不存在")
    cfg = await config_service.get_effective_config(db)
    merged_vars = {**(p.variable_values or {}), **(variable_values or {})}
    rendered = render_template(p.system_message, merged_vars)
    p_mc = p.model_cfg if isinstance(p.model_cfg, dict) else {}
    model_name = model_override or p_mc.get("model") or resolve_default_model(cfg)
    p_temp = p_mc.get("temperature")
    p_max_tokens = p_mc.get("max_tokens")

    context_note = ""
    sources_used: list[str] = []
    if kb_ids:
        allowed_kbs = await retrieval_service.get_allowed_kb_ids(
            db, user, kb_ids, admin_bypass=False
        )
        hits = await retrieval_service.retrieve(
            db, query=message, allowed_kb_ids=allowed_kbs, cfg=cfg, top_k=4
        )
        if hits:
            sources_used = [h["source"] for h in hits]
            snippet = "\n".join(f"[{h['source']}] {h['content'][:220]}" for h in hits)
            context_note = f"\n\n## 参考知识库切片\n{snippet}"

    meta: dict[str, Any] = {}
    error_msg = ""
    try:
        async for ev, payload in _run_single_model_text(
            model_name=model_name,
            rendered_system=rendered,
            message=message,
            cfg=cfg,
            context_note=context_note,
            temperature=float(p_temp) if p_temp is not None else None,
            max_tokens=int(p_max_tokens) if p_max_tokens is not None else None,
        ):
            if ev == "token":
                yield _sse("token", payload)
            else:
                meta = payload
    except Exception as exc:
        error_msg = str(exc)[:240]
        logger.warning("prompt_playground_stream_error", error=error_msg)
        yield _sse("error", {"message": error_msg})

    async with AsyncSessionLocal() as log_db:
        await audit_service.record_llm_usage(
            log_db,
            user_id=user.get("user_id"),
            username=user.get("username", ""),
            conversation_id=None,
            prompt_id=prompt_id,
            api_key_id=user.get("api_key_id"),
            mode="prompt",
            provider=str(cfg.get("llm_provider") or ""),
            model=str(meta.get("model") or model_name),
            prompt_tokens=int(meta.get("prompt_tokens") or 0),
            completion_tokens=int(meta.get("completion_tokens") or 0),
            ttft_ms=int(meta.get("ttft_ms") or 0),
            latency_ms=int(meta.get("latency_ms") or 0),
            status="error" if error_msg else "ok",
            error_message=error_msg,
            query_preview=message[:280],
            response_preview=str(meta.get("text") or "")[:600],
            trace_detail={
                "prompt_name": p.name,
                "prompt_snapshot": rendered[:400],
                "sources": sources_used,
                "variables": merged_vars,
                "spans": [
                    *(
                        [
                            {
                                "step": 1,
                                "action": "retrieval",
                                "name": "知识库上下文检索",
                                "source": "retrieval",
                                "input": message[:200],
                                "output": f"命中 {len(sources_used)} 条切片",
                                "start_ms": 0,
                                "duration_ms": 0,
                                "meta": f"引用 {len(sources_used)} 个来源",
                            }
                        ]
                        if sources_used
                        else []
                    ),
                    {
                        "step": 2 if sources_used else 1,
                        "action": "llm_response",
                        "name": f"Prompt 推理 · {meta.get('model') or model_name}",
                        "source": "llm",
                        "input": rendered[:300],
                        "output": str(meta.get("text") or "")[:400],
                        "start_ms": 0,
                        "duration_ms": max(1, int(meta.get("latency_ms") or 0)),
                        "meta": f"TTFT {int(meta.get('ttft_ms') or 0)}ms · {int(meta.get('prompt_tokens') or 0) + int(meta.get('completion_tokens') or 0)} tok",
                    },
                ],
            },
        )
    if meta:
        yield _sse("usage", {k: v for k, v in meta.items() if k != "text"})
    yield _sse("done", {"prompt_id": prompt_id})


async def stream_prompt_compare(
    db: AsyncSession,
    *,
    prompt_id: str,
    user: dict[str, Any],
    message: str,
    variable_values: dict[str, Any],
    model_a: str | None = None,
    model_b: str | None = None,
    kb_ids: list[str] | None = None,
) -> AsyncGenerator[str, None]:
    p = (
        await db.execute(select(PromptTemplate).where(PromptTemplate.id == prompt_id))
    ).scalar_one_or_none()
    if not p:
        raise NotFoundError("提示词模板不存在")
    cfg = await config_service.get_effective_config(db)
    merged_vars = {**(p.variable_values or {}), **(variable_values or {})}
    rendered = render_template(p.system_message, merged_vars)
    p_mc = p.model_cfg if isinstance(p.model_cfg, dict) else {}
    m_a = model_a or p_mc.get("model") or resolve_default_model(cfg)
    m_b = model_b or resolve_compare_model_b(cfg, m_a)
    p_temp = p_mc.get("temperature")
    p_max_tokens = p_mc.get("max_tokens")

    context_note = ""
    if kb_ids:
        allowed_kbs = await retrieval_service.get_allowed_kb_ids(
            db, user, kb_ids, admin_bypass=False
        )
        hits = await retrieval_service.retrieve(
            db, query=message, allowed_kb_ids=allowed_kbs, cfg=cfg, top_k=4
        )
        if hits:
            snippet = "\n".join(f"[{h['source']}] {h['content'][:220]}" for h in hits)
            context_note = f"\n\n## 参考知识库切片\n{snippet}"

    queue: asyncio.Queue[tuple[str, Any]] = asyncio.Queue()
    metas: dict[str, dict[str, Any]] = {}
    errors: dict[str, str] = {}

    async def _pump(side: str, model_name: str) -> None:
        try:
            async for ev, payload in _run_single_model_text(
                model_name=model_name,
                rendered_system=rendered,
                message=message,
                cfg=cfg,
                context_note=context_note,
                temperature=float(p_temp) if p_temp is not None else None,
                max_tokens=int(p_max_tokens) if p_max_tokens is not None else None,
            ):
                if ev == "token":
                    await queue.put((f"token_{side}", payload))
                else:
                    metas[side] = payload
                    await queue.put((f"meta_{side}", {k: v for k, v in payload.items() if k != "text"}))
        except Exception as exc:
            err_msg = str(exc)[:240]
            errors[side] = err_msg
            await queue.put((f"error_{side}", {"message": err_msg}))
        finally:
            await queue.put((f"_end_{side}", None))

    task_a = asyncio.create_task(_pump("a", m_a))
    task_b = asyncio.create_task(_pump("b", m_b))
    finished = 0
    while finished < 2:
        ev, data = await queue.get()
        if ev.startswith("_end_"):
            finished += 1
        else:
            yield _sse(ev, data)
    await asyncio.gather(task_a, task_b)

    async with AsyncSessionLocal() as log_db:
        for side, fallback_m in (("a", m_a), ("b", m_b)):
            m = metas.get(side) or {}
            err_str = errors.get(side, "")
            await audit_service.record_llm_usage(
                log_db,
                user_id=user.get("user_id"),
                username=user.get("username", ""),
                conversation_id=None,
                prompt_id=prompt_id,
                api_key_id=user.get("api_key_id"),
                mode="prompt_compare",
                provider=str(cfg.get("llm_provider") or ""),
                model=str(m.get("model") or fallback_m),
                prompt_tokens=int(m.get("prompt_tokens") or 0),
                completion_tokens=int(m.get("completion_tokens") or 0),
                ttft_ms=int(m.get("ttft_ms") or 0),
                latency_ms=int(m.get("latency_ms") or 0),
                status="error" if err_str else "ok",
                error_message=err_str,
                query_preview=message[:280],
                response_preview=str(m.get("text") or "")[:600],
                trace_detail={
                    "side": side,
                    "prompt_name": p.name,
                    "spans": [
                        {
                            "step": 1,
                            "action": "llm_response",
                            "name": f"对比推理 {side.upper()} · {m.get('model') or fallback_m}",
                            "source": "llm",
                            "input": rendered[:300],
                            "output": str(m.get("text") or "")[:400],
                            "start_ms": 0,
                            "duration_ms": max(1, int(m.get("latency_ms") or 0)),
                            "meta": f"TTFT {int(m.get('ttft_ms') or 0)}ms · {int(m.get('prompt_tokens') or 0) + int(m.get('completion_tokens') or 0)} tok",
                        }
                    ],
                },
            )
    yield _sse("done", {"prompt_id": prompt_id})
