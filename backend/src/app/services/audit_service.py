"""Audit log recording, classification, LLM usage telemetry, correlation, export, retention, and dashboard aggregations."""

from __future__ import annotations

import csv
import io
import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import Request
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BadRequestError, NotFoundError
from app.core.logging import get_request_id
from app.core.redis import redis_manager
from app.models.audit import AuditLog, LlmUsageLog
from app.models.chat import Conversation
from app.models.knowledge import Document, KnowledgeBase
from app.models.platform import ApiKey, EvalDataset, PromptTemplate
from app.models.user import User

SLOW_TRACE_THRESHOLD_MS = 3000

AUDIT_CATEGORY_LABELS: dict[str, str] = {
    "auth": "认证与会话",
    "users": "成员与权限",
    "api_keys": "API 密钥治理",
    "knowledge": "知识库与文档",
    "config": "系统与空间配置",
    "prompts_evals": "提示词、评测与任务",
    "telemetry": "日志治理",
}

TRACE_MODE_LABELS: dict[str, str] = {
    "agent": "Agent 智能体",
    "agent_resume": "HITL 审批续跑",
    "rag": "RAG 检索问答",
    "prompt": "提示词调试",
    "prompt_compare": "提示词双模型对比",
    "openai": "OpenAI 兼容接口",
    "eval": "评测任务执行",
    "eval_gen": "评测集 AI 生成",
}

_ACTION_LABELS: dict[str, str] = {
    "auth.login": "账号登录",
    "auth.force_login": "强制接管登录",
    "auth.logout": "退出登录",
    "auth.session_revoke": "撤销会话",
    "auth.sessions_revoke_other": "撤销其他会话",
    "auth.profile_update": "更新个人资料",
    "auth.password_change": "修改密码",
    "auth.permissions_update": "更新管理员权限",
    "user.create": "创建成员",
    "user.update": "编辑成员",
    "user.delete": "删除成员",
    "user.batch_import": "批量导入成员",
    "user.batch_delete": "批量删除成员",
    "user.batch_update": "批量更新成员",
    "user.force_logout": "强制下线成员",
    "user.clear_data": "清空成员数据",
    "apikey.create": "签发 API 密钥",
    "apikey.update": "更新 API 密钥",
    "apikey.enable": "恢复 API 密钥",
    "apikey.disable": "暂停 API 密钥",
    "apikey.rotate": "轮换 API 密钥",
    "apikey.revoke": "吊销 API 密钥",
    "apikey.delete": "删除 API 密钥",
    "apikey.batch_revoke": "批量吊销 API 密钥",
    "apikey.batch_delete": "批量删除 API 密钥",
    "apikey.personal.create": "签发个人密钥",
    "apikey.personal.update": "更新个人密钥",
    "apikey.personal.enable": "恢复个人密钥",
    "apikey.personal.disable": "暂停个人密钥",
    "apikey.personal.rotate": "轮换个人密钥",
    "apikey.personal.revoke": "吊销个人密钥",
    "apikey.personal.delete": "删除个人密钥",
    "knowledge_base.create": "创建知识库",
    "knowledge_base.update": "更新知识库",
    "knowledge_base.delete": "删除知识库",
    "knowledge_base.members_update": "调整知识库成员权限",
    "document.upload": "上传文档",
    "document.bulk_upload": "批量上传文档",
    "document.delete": "删除文档",
    "document.batch_delete": "批量删除文档",
    "agent_config.update": "更新运行配置",
    "agent_config.reset": "重置运行配置",
    "agent_config.test_llm": "测试模型连通性",
    "agent_config.embedding_delete": "删除本地向量模型",
    "agent_config.embedding_apply": "应用向量模型重索引",
    "agent_profile.create": "创建智能体配置",
    "agent_profile.update": "更新智能体配置",
    "agent_profile.delete": "删除智能体配置",
    "mcp_server.create": "创建 MCP 服务",
    "mcp_server.update": "更新 MCP 服务",
    "mcp_server.delete": "删除 MCP 服务",
    "mcp_server.test": "测试 MCP 服务",
    "workspace.create": "创建工作空间",
    "workspace.update": "更新工作空间",
    "workspace.delete": "删除工作空间",
    "prompt.create": "创建提示词模板",
    "prompt.publish": "发布提示词版本",
    "prompt.delete": "删除提示词模板",
    "eval.case_from_trace": "从追踪沉淀评测用例",
    "job.trigger_reindex": "触发全量重索引",
    "audit.cleanup": "清理历史日志",
    "hitl.resolve": "处理 HITL 人工审批",
}

_HIGH_RISK_TOKENS = (
    "delete",
    "clear",
    "revoke",
    "force_logout",
    "permissions",
    "reset",
    "cleanup",
    "purge",
)
_MEDIUM_RISK_TOKENS = (
    "create",
    "update",
    "rotate",
    "disable",
    "enable",
    "force_login",
    "upload",
    "publish",
    "batch",
    "retry",
    "cancel",
    "toggle",
    "apply",
    "case_from_trace",
    "trigger_reindex",
)


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _parse_iso_dt(raw: str | None) -> datetime | None:
    val = (raw or "").strip()
    if not val:
        return None
    try:
        parsed = datetime.fromisoformat(val.replace("Z", "+00:00"))
        return _ensure_utc(parsed)
    except ValueError:
        return None


def classify_audit_action(action: str, resource_type: str = "") -> dict[str, str]:
    act = (action or "").lower()
    rt = (resource_type or "").lower()

    if act.startswith("audit.") or rt in ("audit_log", "llm_usage_log"):
        category = "telemetry"
    elif act.startswith("auth."):
        category = "auth"
    elif act.startswith("user.") or rt == "user":
        category = "users"
    elif act.startswith("apikey.") or rt == "api_key":
        category = "api_keys"
    elif act.startswith("knowledge_base.") or act.startswith("document.") or rt in (
        "knowledge_base",
        "document",
    ):
        category = "knowledge"
    elif (
        act.startswith("agent_config.")
        or act.startswith("agent_profile.")
        or act.startswith("mcp_server.")
        or act.startswith("workspace.")
        or rt in ("system_config", "agent_profile", "mcp_server", "workspace", "embedding_model")
    ):
        category = "config"
    else:
        category = "prompts_evals"

    if any(tok in act for tok in _HIGH_RISK_TOKENS):
        risk = "high"
    elif any(tok in act for tok in _MEDIUM_RISK_TOKENS):
        risk = "medium"
    else:
        risk = "low"

    label = _ACTION_LABELS.get(action, action)
    return {
        "category": category,
        "category_label": AUDIT_CATEGORY_LABELS.get(category, category),
        "risk": risk,
        "action_label": label,
    }


def _parse_trace_raw_id(trace_id: str | int) -> int:
    raw = str(trace_id or "").strip()
    if raw.startswith("tr-"):
        raw = raw[3:]
    if not raw.isdigit():
        raise NotFoundError("追踪记录不存在", code="TRACE_NOT_FOUND")
    return int(raw)


def _serialize_audit_log(r: AuditLog) -> dict[str, Any]:
    cls_info = classify_audit_action(r.action, r.resource_type)
    return {
        "id": r.id,
        "user_id": r.user_id,
        "username": r.username,
        "action": r.action,
        "action_label": cls_info["action_label"],
        "category": cls_info["category"],
        "category_label": cls_info["category_label"],
        "risk": cls_info["risk"],
        "resource_type": r.resource_type,
        "resource_id": r.resource_id,
        "detail": r.detail if isinstance(r.detail, dict) else {},
        "ip_address": r.ip_address or "",
        "request_id": r.request_id or "",
        "created_at": r.created_at.isoformat() if r.created_at else "",
    }


def normalize_trace_spans(r: LlmUsageLog) -> list[dict[str, Any]]:
    detail = r.trace_detail if isinstance(r.trace_detail, dict) else {}
    raw_spans = detail.get("spans")
    out: list[dict[str, Any]] = []
    if isinstance(raw_spans, list) and len(raw_spans) > 0:
        for idx, sp in enumerate(raw_spans, start=1):
            if not isinstance(sp, dict):
                continue
            out.append(
                {
                    "step": int(sp.get("step") or idx),
                    "action": str(sp.get("action") or "span"),
                    "name": str(sp.get("name") or f"阶段 {idx}"),
                    "source": str(sp.get("source") or "llm"),
                    "server_name": str(sp.get("server_name") or ""),
                    "input": str(sp.get("input") or ""),
                    "output": str(sp.get("output") or ""),
                    "start_ms": int(sp.get("start_ms") if sp.get("start_ms") is not None else sp.get("startMs") or 0),
                    "duration_ms": int(
                        sp.get("duration_ms")
                        if sp.get("duration_ms") is not None
                        else sp.get("durationMs") or 0
                    ),
                    "meta": str(sp.get("meta") or ""),
                }
            )
    if not out:
        out.append(
            {
                "step": 1,
                "action": "llm_response",
                "name": f"{r.model or 'LLM'} 生成响应",
                "source": "llm",
                "server_name": "",
                "input": (r.query_preview or "")[:400],
                "output": (r.response_preview or r.error_message or "")[:500],
                "start_ms": 0,
                "duration_ms": max(1, int(r.latency_ms or 0)),
                "meta": f"TTFT {int(r.ttft_ms or 0)}ms · {int(r.total_tokens or 0)} tok",
            }
        )
    return out


def _serialize_trace_item(
    r: LlmUsageLog,
    key_meta: dict[str, tuple[str, str]] | None = None,
) -> dict[str, Any]:
    km = (key_meta or {}).get(r.api_key_id or "", ("", ""))
    detail = r.trace_detail if isinstance(r.trace_detail, dict) else {}
    spans = detail.get("spans") if isinstance(detail.get("spans"), list) else []
    span_count = len(spans) if len(spans) > 0 else 1
    return {
        "id": f"tr-{r.id}",
        "raw_id": r.id,
        "timestamp": r.created_at.isoformat() if r.created_at else "",
        "username": r.username,
        "conversation_id": r.conversation_id,
        "prompt_id": r.prompt_id,
        "api_key_id": r.api_key_id,
        "api_key_name": km[0] or None,
        "api_key_prefix": km[1] or None,
        "request_id": r.request_id or "",
        "mode": r.mode,
        "provider": r.provider or "",
        "model": r.model,
        "status": r.status,
        "prompt_tokens": int(r.prompt_tokens or 0),
        "completion_tokens": int(r.completion_tokens or 0),
        "total_tokens": int(r.total_tokens or 0),
        "cost_usd": round(int(r.cost_usd_micros or 0) / 1_000_000, 6),
        "ttft_ms": int(r.ttft_ms or 0),
        "latency_ms": int(r.latency_ms or 0),
        "tool_calls_count": int(r.tool_calls_count or 0),
        "span_count": span_count,
        "query_preview": r.query_preview or "",
        "response_preview": r.response_preview or "",
        "error_message": r.error_message or "",
        "trace_detail": detail,
    }


async def record_audit(
    db: AsyncSession,
    *,
    action: str,
    user: dict[str, Any] | None = None,
    resource_type: str = "",
    resource_id: str = "",
    detail: dict[str, Any] | None = None,
    request: Request | None = None,
    commit: bool = True,
) -> None:
    ip = ""
    if request is not None:
        fwd = request.headers.get("x-forwarded-for", "")
        ip = fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "")
    entry = AuditLog(
        user_id=(user or {}).get("user_id") or (user or {}).get("id"),
        username=(user or {}).get("username", ""),
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id),
        detail=detail or {},
        ip_address=ip,
        request_id=get_request_id(),
    )
    db.add(entry)
    if commit:
        await db.commit()
        try:
            await db.refresh(entry)
            await redis_manager.publish_telemetry_event(
                "audit_created", _serialize_audit_log(entry)
            )
        except Exception:
            pass


_MODEL_RATES_PER_M: list[tuple[str, float, float]] = [
    ("gemini-2.5-flash-lite", 0.10, 0.40),
    ("gemini-3.1-flash-lite", 0.25, 1.50),
    ("gpt-4o-mini", 0.15, 0.60),
    ("deepseek-v3.2", 0.26, 0.38),
    ("deepseek-chat", 0.26, 0.38),
    ("gpt-4.1-mini", 0.40, 1.60),
    ("gpt-4.1", 2.00, 8.00),
    ("claude-sonnet", 3.00, 15.00),
]


def _estimate_cost_usd_micros(model: str, prompt_tokens: int, completion_tokens: int) -> int:
    total = prompt_tokens + completion_tokens
    if total <= 0:
        return 0
    model_l = (model or "").lower()
    in_rate, out_rate = 0.50, 2.00
    for key, r_in, r_out in _MODEL_RATES_PER_M:
        if key in model_l:
            in_rate, out_rate = r_in, r_out
            break
    # $1 / 1M tokens == 1 micro-dollar per token
    return max(1, round(prompt_tokens * in_rate + completion_tokens * out_rate))


async def record_llm_usage(
    db: AsyncSession,
    *,
    user_id: str | None,
    username: str,
    conversation_id: str | None,
    mode: str,
    provider: str,
    model: str,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    total_tokens: int = 0,
    ttft_ms: int = 0,
    latency_ms: int = 0,
    tool_calls_count: int = 0,
    status: str = "ok",
    error_message: str = "",
    prompt_id: str | None = None,
    api_key_id: str | None = None,
    request_id: str | None = None,
    query_preview: str = "",
    response_preview: str = "",
    trace_detail: dict[str, Any] | None = None,
    cost_usd_micros: int = 0,
) -> None:
    total = total_tokens or (prompt_tokens + completion_tokens)
    est_cost = cost_usd_micros or _estimate_cost_usd_micros(model, prompt_tokens, completion_tokens)
    req_id = request_id if request_id is not None else get_request_id()
    log = LlmUsageLog(
        user_id=user_id,
        username=username,
        conversation_id=conversation_id,
        prompt_id=prompt_id,
        api_key_id=api_key_id,
        request_id=(req_id or "")[:64],
        mode=mode,
        provider=provider,
        model=model,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total,
        ttft_ms=ttft_ms,
        latency_ms=latency_ms,
        tool_calls_count=tool_calls_count,
        cost_usd_micros=est_cost,
        query_preview=(query_preview or "")[:300],
        response_preview=(response_preview or "")[:600],
        trace_detail=trace_detail or {},
        status=status,
        error_message=(error_message or "")[:500],
    )
    db.add(log)
    await db.commit()
    try:
        await db.refresh(log)
        await redis_manager.publish_telemetry_event(
            "trace_created",
            {
                "id": f"tr-{log.id}",
                "raw_id": log.id,
                "username": log.username,
                "mode": log.mode,
                "model": log.model,
                "status": log.status,
                "total_tokens": int(log.total_tokens or 0),
                "latency_ms": int(log.latency_ms or 0),
                "api_key_id": log.api_key_id,
                "query_preview": log.query_preview or "",
                "timestamp": log.created_at.isoformat() if log.created_at else "",
            },
        )
    except Exception:
        pass


async def get_telemetry_meta(db: AsyncSession) -> dict[str, Any]:
    model_rows = (
        await db.execute(
            select(LlmUsageLog.model)
            .where(LlmUsageLog.model != "")
            .distinct()
            .order_by(LlmUsageLog.model.asc())
        )
    ).all()
    resource_rows = (
        await db.execute(
            select(AuditLog.resource_type)
            .where(AuditLog.resource_type != "")
            .distinct()
            .order_by(AuditLog.resource_type.asc())
        )
    ).all()
    return {
        "models": [str(r[0]) for r in model_rows if r[0]],
        "modes": [{"key": k, "label": v} for k, v in TRACE_MODE_LABELS.items()],
        "audit_categories": [{"key": k, "label": v} for k, v in AUDIT_CATEGORY_LABELS.items()],
        "resource_types": [str(r[0]) for r in resource_rows if r[0]],
        "slow_threshold_ms": SLOW_TRACE_THRESHOLD_MS,
    }


def _apply_audit_base_filters(
    rows: list[AuditLog],
    *,
    q: str = "",
    action: str = "",
    username: str = "",
    resource_type: str = "",
    ip_address: str = "",
    request_id: str = "",
    days: int | None = None,
    start_time: str = "",
    end_time: str = "",
) -> list[dict[str, Any]]:
    now = datetime.now(UTC)
    start_dt = _parse_iso_dt(start_time)
    if start_dt is None and days is not None and int(days) > 0:
        start_dt = now - timedelta(days=int(days))
    end_dt = _parse_iso_dt(end_time)

    q_l = (q or "").strip().lower()
    act_l = (action or "").strip().lower()
    user_l = (username or "").strip().lower()
    rt_v = (resource_type or "").strip()
    ip_l = (ip_address or "").strip().lower()
    req_v = (request_id or "").strip()

    out: list[dict[str, Any]] = []
    for r in rows:
        dt = _ensure_utc(r.created_at)
        if start_dt is not None and dt is not None and dt < start_dt:
            continue
        if end_dt is not None and dt is not None and dt > end_dt:
            continue
        if act_l and act_l not in (r.action or "").lower():
            continue
        if user_l and user_l not in (r.username or "").lower():
            continue
        if rt_v and r.resource_type != rt_v:
            continue
        if ip_l and ip_l not in (r.ip_address or "").lower():
            continue
        if req_v and (r.request_id or "") != req_v:
            continue
        item = _serialize_audit_log(r)
        if q_l:
            detail_str = json.dumps(item["detail"], ensure_ascii=False).lower()
            hay = (
                f"{item['username']} {item['action']} {item['action_label']} "
                f"{item['resource_type']} {item['resource_id']} {item['ip_address']} "
                f"{item['request_id']} {detail_str}"
            ).lower()
            if q_l not in hay:
                continue
        out.append(item)
    return out


async def list_audit_logs(
    db: AsyncSession,
    *,
    page: int = 1,
    page_size: int = 20,
    q: str = "",
    action: str = "",
    username: str = "",
    resource_type: str = "",
    category: str = "",
    risk: str = "",
    ip_address: str = "",
    request_id: str = "",
    days: int | None = None,
    start_time: str = "",
    end_time: str = "",
) -> dict[str, Any]:
    rows = (
        await db.execute(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(5000))
    ).scalars().all()
    base_items = _apply_audit_base_filters(
        list(rows),
        q=q,
        action=action,
        username=username,
        resource_type=resource_type,
        ip_address=ip_address,
        request_id=request_id,
        days=days,
        start_time=start_time,
        end_time=end_time,
    )

    stats: dict[str, Any] = {
        "total": len(base_items),
        "high_risk": 0,
        "medium_risk": 0,
        "low_risk": 0,
        "unique_users": 0,
        "unique_ips": 0,
        "by_category": {},
    }
    users_set: set[str] = set()
    ips_set: set[str] = set()
    by_cat: dict[str, int] = {}
    for item in base_items:
        if item["risk"] == "high":
            stats["high_risk"] += 1
        elif item["risk"] == "medium":
            stats["medium_risk"] += 1
        else:
            stats["low_risk"] += 1
        if item["username"]:
            users_set.add(item["username"])
        if item["ip_address"]:
            ips_set.add(item["ip_address"])
        ck = item["category"]
        by_cat[ck] = by_cat.get(ck, 0) + 1
    stats["unique_users"] = len(users_set)
    stats["unique_ips"] = len(ips_set)
    stats["by_category"] = by_cat

    cat_v = (category or "").strip()
    risk_v = (risk or "").strip().lower()
    filtered = [
        item
        for item in base_items
        if (not cat_v or cat_v == "all" or item["category"] == cat_v)
        and (not risk_v or risk_v == "all" or item["risk"] == risk_v)
    ]

    total = len(filtered)
    safe_page = max(1, int(page))
    safe_size = max(1, min(100, int(page_size)))
    start = (safe_page - 1) * safe_size
    page_items = filtered[start : start + safe_size]

    return {
        "total": total,
        "page": safe_page,
        "page_size": safe_size,
        "items": page_items,
        "stats": stats,
    }


async def get_audit_log_detail(db: AsyncSession, log_id: int) -> dict[str, Any]:
    row = (await db.execute(select(AuditLog).where(AuditLog.id == log_id))).scalar_one_or_none()
    if not row:
        raise NotFoundError("审计日志不存在", code="AUDIT_LOG_NOT_FOUND")
    item = _serialize_audit_log(row)

    correlated_audits: list[dict[str, Any]] = []
    correlated_traces: list[dict[str, Any]] = []
    if row.request_id:
        other_audits = (
            await db.execute(
                select(AuditLog)
                .where(AuditLog.request_id == row.request_id, AuditLog.id != row.id)
                .order_by(AuditLog.created_at.asc())
                .limit(20)
            )
        ).scalars().all()
        correlated_audits = [_serialize_audit_log(a) for a in other_audits]

        trace_rows = (
            await db.execute(
                select(LlmUsageLog)
                .where(LlmUsageLog.request_id == row.request_id)
                .order_by(LlmUsageLog.created_at.asc())
                .limit(20)
            )
        ).scalars().all()
        if trace_rows:
            key_ids = list({t.api_key_id for t in trace_rows if t.api_key_id})
            km = await _load_api_key_meta_map(db, key_ids)
            correlated_traces = [_serialize_trace_item(t, km) for t in trace_rows]

    return {
        "log": item,
        "correlated_audits": correlated_audits,
        "correlated_traces": correlated_traces,
    }


async def _load_api_key_meta_map(
    db: AsyncSession, key_ids: list[str]
) -> dict[str, tuple[str, str]]:
    if not key_ids:
        return {}
    rows = (
        await db.execute(
            select(ApiKey.id, ApiKey.name, ApiKey.key_prefix).where(ApiKey.id.in_(key_ids))
        )
    ).all()
    return {str(kr[0]): (str(kr[1]), str(kr[2])) for kr in rows}


async def list_usage_logs(
    db: AsyncSession,
    *,
    page: int = 1,
    page_size: int = 20,
    model: str = "",
    status: str = "",
    username: str = "",
) -> dict[str, Any]:
    stmt = select(LlmUsageLog)
    count_stmt = select(func.count()).select_from(LlmUsageLog)
    if model:
        stmt = stmt.where(LlmUsageLog.model.ilike(f"%{model}%"))
        count_stmt = count_stmt.where(LlmUsageLog.model.ilike(f"%{model}%"))
    if status:
        stmt = stmt.where(LlmUsageLog.status == status)
        count_stmt = count_stmt.where(LlmUsageLog.status == status)
    if username:
        stmt = stmt.where(LlmUsageLog.username.ilike(f"%{username}%"))
        count_stmt = count_stmt.where(LlmUsageLog.username.ilike(f"%{username}%"))

    total = (await db.execute(count_stmt)).scalar() or 0
    rows = (
        await db.execute(
            stmt.order_by(LlmUsageLog.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().all()
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [
            {
                "id": r.id,
                "user_id": r.user_id,
                "username": r.username,
                "conversation_id": r.conversation_id,
                "mode": r.mode,
                "provider": r.provider,
                "model": r.model,
                "prompt_tokens": r.prompt_tokens,
                "completion_tokens": r.completion_tokens,
                "total_tokens": r.total_tokens,
                "ttft_ms": r.ttft_ms,
                "latency_ms": r.latency_ms,
                "tool_calls_count": r.tool_calls_count,
                "status": r.status,
                "error_message": r.error_message,
                "created_at": r.created_at.isoformat() if r.created_at else "",
            }
            for r in rows
        ],
    }


async def get_dashboard_overview(db: AsyncSession) -> dict[str, Any]:
    total_kbs = (await db.execute(select(func.count()).select_from(KnowledgeBase))).scalar() or 0
    total_docs = (await db.execute(select(func.count()).select_from(Document))).scalar() or 0
    total_chunks = (await db.execute(select(func.sum(Document.chunk_count)))).scalar() or 0
    ready_docs = (
        await db.execute(
            select(func.count()).select_from(Document).where(Document.status == "ready")
        )
    ).scalar() or 0
    failed_docs = (
        await db.execute(
            select(func.count()).select_from(Document).where(Document.status == "failed")
        )
    ).scalar() or 0
    pending_docs = (
        await db.execute(
            select(func.count())
            .select_from(Document)
            .where(Document.status.in_(["pending", "parsing", "embedding"]))
        )
    ).scalar() or 0

    users = (await db.execute(select(User))).scalars().all()
    employees = 0
    employees_online = 0
    admins = 0
    admins_online = 0
    for u in users:
        online = await redis_manager.is_user_online(u.id)
        if u.role in ("admin", "super_admin"):
            admins += 1
            if online:
                admins_online += 1
        else:
            employees += 1
            if online:
                employees_online += 1

    total_conversations = (
        await db.execute(select(func.count()).select_from(Conversation))
    ).scalar() or 0

    now = datetime.now(UTC)
    start_day = (now - timedelta(days=6)).replace(hour=0, minute=0, second=0, microsecond=0)
    usage_rows = (
        await db.execute(select(LlmUsageLog).where(LlmUsageLog.created_at >= start_day))
    ).scalars().all()

    daily: dict[str, dict[str, int]] = {}
    for i in range(7):
        d = (start_day + timedelta(days=i)).strftime("%Y-%m-%d")
        daily[d] = {"calls": 0, "tokens": 0, "errors": 0, "latency_sum": 0}

    total_tokens_7d = 0
    latency_sum_7d = 0
    calls_7d = len(usage_rows)
    for row in usage_rows:
        dt = _ensure_utc(row.created_at)
        if dt is None:
            continue
        key = dt.strftime("%Y-%m-%d")
        if key not in daily:
            continue
        daily[key]["calls"] += 1
        daily[key]["tokens"] += row.total_tokens
        daily[key]["latency_sum"] += row.latency_ms
        if row.status != "ok":
            daily[key]["errors"] += 1
        total_tokens_7d += row.total_tokens
        latency_sum_7d += row.latency_ms

    daily_series = [
        {
            "date": date_str,
            "calls": vals["calls"],
            "tokens": vals["tokens"],
            "errors": vals["errors"],
            "avg_latency_ms": round(vals["latency_sum"] / vals["calls"]) if vals["calls"] else 0,
        }
        for date_str, vals in daily.items()
    ]

    return {
        "total_kbs": total_kbs,
        "total_docs": total_docs,
        "ready_docs": ready_docs,
        "pending_docs": pending_docs,
        "failed_docs": failed_docs,
        "total_chunks": int(total_chunks),
        "total_users": len(users),
        "employees": employees,
        "employees_online": employees_online,
        "admins": admins,
        "admins_online": admins_online,
        "total_conversations": total_conversations,
        "calls_7d": calls_7d,
        "tokens_7d": total_tokens_7d,
        "avg_latency_ms_7d": round(latency_sum_7d / calls_7d) if calls_7d else 0,
        "daily_usage": daily_series,
    }


async def get_usage_stats(db: AsyncSession, *, days: int = 14) -> dict[str, Any]:
    span_days = max(1, min(90, int(days)))
    now = datetime.now(UTC)
    start_day = (now - timedelta(days=span_days - 1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    rows = (
        await db.execute(select(LlmUsageLog).where(LlmUsageLog.created_at >= start_day))
    ).scalars().all()

    daily_map: dict[str, dict[str, Any]] = {}
    for i in range(span_days):
        d = (start_day + timedelta(days=i)).strftime("%Y-%m-%d")
        daily_map[d] = {
            "date": d,
            "input_tokens": 0,
            "output_tokens": 0,
            "cost_micros": 0,
            "ttft_vals": [],
            "latency_vals": [],
            "requests": 0,
        }

    model_map: dict[str, dict[str, Any]] = {}
    user_map: dict[str, dict[str, Any]] = {}
    total_input = 0
    total_output = 0
    total_cost_micros = 0
    all_ttft: list[int] = []

    for r in rows:
        dt = _ensure_utc(r.created_at)
        if dt is None:
            continue
        key = dt.strftime("%Y-%m-%d")
        if key in daily_map:
            bucket = daily_map[key]
            bucket["input_tokens"] += r.prompt_tokens
            bucket["output_tokens"] += r.completion_tokens
            bucket["cost_micros"] += r.cost_usd_micros or 0
            bucket["requests"] += 1
            if r.ttft_ms:
                bucket["ttft_vals"].append(r.ttft_ms)
            if r.latency_ms:
                bucket["latency_vals"].append(r.latency_ms)

        m_name = r.model or "unknown"
        m_bucket = model_map.setdefault(
            m_name, {"name": m_name, "tokens": 0, "requests": 0, "cost_micros": 0}
        )
        m_bucket["tokens"] += r.total_tokens
        m_bucket["requests"] += 1
        m_bucket["cost_micros"] += r.cost_usd_micros or 0

        u_name = r.username or "system"
        u_bucket = user_map.setdefault(
            u_name,
            {"username": u_name, "requests": 0, "total_tokens": 0, "latency_sum": 0, "cost_micros": 0},
        )
        u_bucket["requests"] += 1
        u_bucket["total_tokens"] += r.total_tokens
        u_bucket["latency_sum"] += r.latency_ms
        u_bucket["cost_micros"] += r.cost_usd_micros or 0

        total_input += r.prompt_tokens
        total_output += r.completion_tokens
        total_cost_micros += r.cost_usd_micros or 0
        if r.ttft_ms:
            all_ttft.append(r.ttft_ms)

    daily_out: list[dict[str, Any]] = []
    for bucket in daily_map.values():
        lats = sorted(bucket["latency_vals"])
        p95 = lats[max(0, int((len(lats) - 1) * 0.95))] if lats else 0
        ttfts = bucket["ttft_vals"]
        daily_out.append(
            {
                "date": bucket["date"][5:],
                "full_date": bucket["date"],
                "input_tokens": bucket["input_tokens"],
                "output_tokens": bucket["output_tokens"],
                "cost_usd": round(bucket["cost_micros"] / 1_000_000, 4),
                "ttft_ms": round(sum(ttfts) / len(ttfts)) if ttfts else 0,
                "p95_ms": p95,
                "requests": bucket["requests"],
            }
        )

    by_model = [
        {
            "name": v["name"],
            "tokens": v["tokens"],
            "requests": v["requests"],
            "cost_usd": round(v["cost_micros"] / 1_000_000, 4),
        }
        for v in sorted(model_map.values(), key=lambda x: x["tokens"], reverse=True)
    ]
    user_rows = (await db.execute(select(User))).scalars().all()
    user_meta = {
        u.username: {
            "display_name": u.display_name or u.username,
            "department": u.department or "默认部门",
            "last_active_at": u.last_login_at.isoformat() if u.last_login_at else "",
        }
        for u in user_rows
    }
    by_user = [
        {
            "username": v["username"],
            "display_name": user_meta.get(v["username"], {}).get("display_name", v["username"]),
            "department": user_meta.get(v["username"], {}).get("department", "默认部门"),
            "last_active_at": user_meta.get(v["username"], {}).get("last_active_at", ""),
            "requests": v["requests"],
            "total_tokens": v["total_tokens"],
            "avg_latency_ms": round(v["latency_sum"] / v["requests"]) if v["requests"] else 0,
            "cost_usd": round(v["cost_micros"] / 1_000_000, 4),
        }
        for v in sorted(user_map.values(), key=lambda x: x["total_tokens"], reverse=True)
    ]
    return {
        "days": span_days,
        "total_tokens": total_input + total_output,
        "total_input_tokens": total_input,
        "total_output_tokens": total_output,
        "total_requests": len(rows),
        "avg_ttft_ms": round(sum(all_ttft) / len(all_ttft)) if all_ttft else 0,
        "total_cost_usd": round(total_cost_micros / 1_000_000, 4),
        "daily": daily_out,
        "by_model": by_model,
        "by_user": by_user,
    }


def _apply_trace_base_stmt(
    stmt: Any,
    *,
    q: str = "",
    mode: str = "",
    model: str = "",
    username: str = "",
    api_key_id: str = "",
    source: str = "",
    conversation_id: str = "",
    request_id: str = "",
    days: int | None = None,
    start_time: str = "",
    end_time: str = "",
) -> Any:
    if q:
        q_clean = q.strip()
        like = f"%{q_clean}%"
        cond = (
            LlmUsageLog.query_preview.ilike(like)
            | LlmUsageLog.response_preview.ilike(like)
            | LlmUsageLog.username.ilike(like)
            | LlmUsageLog.model.ilike(like)
            | LlmUsageLog.request_id.ilike(like)
            | LlmUsageLog.error_message.ilike(like)
        )
        raw_num = q_clean[3:] if q_clean.startswith("tr-") else q_clean
        if raw_num.isdigit():
            cond = cond | (LlmUsageLog.id == int(raw_num))
        stmt = stmt.where(cond)
    if mode and mode != "all":
        stmt = stmt.where(LlmUsageLog.mode == mode)
    if model and model != "all":
        stmt = stmt.where(LlmUsageLog.model.ilike(f"%{model}%"))
    if username:
        stmt = stmt.where(LlmUsageLog.username.ilike(f"%{username}%"))
    if api_key_id:
        stmt = stmt.where(LlmUsageLog.api_key_id == api_key_id)
    if source == "api_key":
        stmt = stmt.where(LlmUsageLog.api_key_id.is_not(None))
    elif source == "web":
        stmt = stmt.where(LlmUsageLog.api_key_id.is_(None))
    if conversation_id:
        stmt = stmt.where(LlmUsageLog.conversation_id == conversation_id)
    if request_id:
        stmt = stmt.where(LlmUsageLog.request_id == request_id)

    start_dt = _parse_iso_dt(start_time)
    if start_dt is None and days is not None and int(days) > 0:
        start_dt = datetime.now(UTC) - timedelta(days=int(days))
    end_dt = _parse_iso_dt(end_time)
    if start_dt is not None:
        stmt = stmt.where(LlmUsageLog.created_at >= start_dt)
    if end_dt is not None:
        stmt = stmt.where(LlmUsageLog.created_at <= end_dt)
    return stmt


async def list_traces(
    db: AsyncSession,
    *,
    page: int = 1,
    page_size: int = 20,
    q: str = "",
    status: str = "",
    mode: str = "",
    model: str = "",
    username: str = "",
    api_key_id: str = "",
    source: str = "",
    conversation_id: str = "",
    request_id: str = "",
    days: int | None = None,
    start_time: str = "",
    end_time: str = "",
    min_latency_ms: int | None = None,
    has_tools: bool | None = None,
    sort_by: str = "created_at",
    sort_order: str = "desc",
) -> dict[str, Any]:
    base_stmt = _apply_trace_base_stmt(
        select(LlmUsageLog),
        q=q,
        mode=mode,
        model=model,
        username=username,
        api_key_id=api_key_id,
        source=source,
        conversation_id=conversation_id,
        request_id=request_id,
        days=days,
        start_time=start_time,
        end_time=end_time,
    )

    # Stats over base scope so KPI cards reflect totals across statuses/thresholds
    stat_rows = (
        await db.execute(base_stmt.order_by(LlmUsageLog.created_at.desc()).limit(5000))
    ).scalars().all()
    ok_count = 0
    error_count = 0
    interrupted_count = 0
    slow_count = 0
    api_key_count = 0
    total_tokens = 0
    total_cost_micros = 0
    latencies: list[int] = []
    for r in stat_rows:
        if r.status == "ok":
            ok_count += 1
        elif r.status == "interrupted":
            interrupted_count += 1
        else:
            error_count += 1
        lat = int(r.latency_ms or 0)
        latencies.append(lat)
        if lat >= SLOW_TRACE_THRESHOLD_MS:
            slow_count += 1
        if r.api_key_id:
            api_key_count += 1
        total_tokens += int(r.total_tokens or 0)
        total_cost_micros += int(r.cost_usd_micros or 0)
    total_base = len(stat_rows)
    latencies_sorted = sorted(latencies)
    p95 = (
        latencies_sorted[max(0, int((len(latencies_sorted) - 1) * 0.95))]
        if latencies_sorted
        else 0
    )
    stats = {
        "total": total_base,
        "ok_count": ok_count,
        "error_count": error_count,
        "interrupted_count": interrupted_count,
        "slow_count": slow_count,
        "api_key_count": api_key_count,
        "success_rate": round((ok_count / total_base) * 100, 1) if total_base else 0.0,
        "avg_latency_ms": round(sum(latencies) / total_base) if total_base else 0,
        "p95_latency_ms": p95,
        "total_tokens": total_tokens,
        "total_cost_usd": round(total_cost_micros / 1_000_000, 4),
    }

    filtered_stmt = base_stmt
    if status and status != "all":
        filtered_stmt = filtered_stmt.where(LlmUsageLog.status == status)
    if min_latency_ms is not None and int(min_latency_ms) > 0:
        filtered_stmt = filtered_stmt.where(LlmUsageLog.latency_ms >= int(min_latency_ms))
    if has_tools is True:
        filtered_stmt = filtered_stmt.where(LlmUsageLog.tool_calls_count > 0)
    elif has_tools is False:
        filtered_stmt = filtered_stmt.where(LlmUsageLog.tool_calls_count == 0)

    count_stmt = select(func.count()).select_from(filtered_stmt.subquery())
    total = (await db.execute(count_stmt)).scalar() or 0

    sort_col_map = {
        "created_at": LlmUsageLog.created_at,
        "latency_ms": LlmUsageLog.latency_ms,
        "total_tokens": LlmUsageLog.total_tokens,
        "ttft_ms": LlmUsageLog.ttft_ms,
        "cost_usd": LlmUsageLog.cost_usd_micros,
    }
    sort_col = sort_col_map.get(sort_by, LlmUsageLog.created_at)
    order_expr = sort_col.asc() if (sort_order or "").lower() == "asc" else sort_col.desc()

    safe_page = max(1, int(page))
    safe_size = max(1, min(100, int(page_size)))
    rows = (
        await db.execute(
            filtered_stmt.order_by(order_expr, LlmUsageLog.id.desc())
            .offset((safe_page - 1) * safe_size)
            .limit(safe_size)
        )
    ).scalars().all()

    key_ids = list({r.api_key_id for r in rows if r.api_key_id})
    key_meta = await _load_api_key_meta_map(db, key_ids)

    return {
        "total": total,
        "page": safe_page,
        "page_size": safe_size,
        "items": [_serialize_trace_item(r, key_meta) for r in rows],
        "stats": stats,
    }


async def get_trace_detail(db: AsyncSession, trace_id: str | int) -> dict[str, Any]:
    raw_id = _parse_trace_raw_id(trace_id)
    row = (await db.execute(select(LlmUsageLog).where(LlmUsageLog.id == raw_id))).scalar_one_or_none()
    if not row:
        raise NotFoundError("追踪记录不存在", code="TRACE_NOT_FOUND")

    key_meta = await _load_api_key_meta_map(db, [row.api_key_id] if row.api_key_id else [])
    item = _serialize_trace_item(row, key_meta)
    item["spans"] = normalize_trace_spans(row)

    detail = row.trace_detail if isinstance(row.trace_detail, dict) else {}
    raw_sources = detail.get("sources")
    normalized_sources: list[dict[str, Any]] = []
    if isinstance(raw_sources, list):
        for s in raw_sources:
            if isinstance(s, dict):
                normalized_sources.append(
                    {
                        "source": str(s.get("source") or ""),
                        "kb_name": str(s.get("kb_name") or ""),
                        "chunk_index": s.get("chunk_index", 0),
                        "score": s.get("score", 0),
                        "content": str(s.get("content") or ""),
                    }
                )
            elif isinstance(s, str) and s.strip():
                normalized_sources.append({"source": s.strip(), "kb_name": "", "chunk_index": 0, "score": 0, "content": ""})
    item["sources"] = normalized_sources

    prompt_name = ""
    if row.prompt_id:
        p = (
            await db.execute(select(PromptTemplate.name).where(PromptTemplate.id == row.prompt_id))
        ).scalar_one_or_none()
        prompt_name = str(p or "")

    conv_title = ""
    related_traces: list[dict[str, Any]] = []
    if row.conversation_id:
        c = (
            await db.execute(
                select(Conversation.title).where(Conversation.id == row.conversation_id)
            )
        ).scalar_one_or_none()
        conv_title = str(c or "")
        sib_rows = (
            await db.execute(
                select(LlmUsageLog)
                .where(
                    LlmUsageLog.conversation_id == row.conversation_id,
                    LlmUsageLog.id != row.id,
                )
                .order_by(LlmUsageLog.created_at.desc())
                .limit(10)
            )
        ).scalars().all()
        sib_key_ids = list({s.api_key_id for s in sib_rows if s.api_key_id})
        sib_km = await _load_api_key_meta_map(db, sib_key_ids)
        related_traces = [_serialize_trace_item(s, sib_km) for s in sib_rows]

    correlated_audits: list[dict[str, Any]] = []
    if row.request_id:
        audit_rows = (
            await db.execute(
                select(AuditLog)
                .where(AuditLog.request_id == row.request_id)
                .order_by(AuditLog.created_at.asc())
                .limit(20)
            )
        ).scalars().all()
        correlated_audits = [_serialize_audit_log(a) for a in audit_rows]

    return {
        "trace": item,
        "prompt_name": prompt_name,
        "conversation_title": conv_title,
        "related_traces": related_traces,
        "correlated_audits": correlated_audits,
    }


async def convert_trace_to_eval_case(
    db: AsyncSession,
    trace_id: str | int,
    *,
    user: dict[str, Any],
    payload: dict[str, Any],
) -> dict[str, Any]:
    raw_id = _parse_trace_raw_id(trace_id)
    row = (await db.execute(select(LlmUsageLog).where(LlmUsageLog.id == raw_id))).scalar_one_or_none()
    if not row:
        raise NotFoundError("追踪记录不存在", code="TRACE_NOT_FOUND")

    dataset_id = (payload.get("dataset_id") or "").strip() or None
    new_name = (payload.get("new_dataset_name") or "").strip()
    if not dataset_id and not new_name:
        raise BadRequestError("请选择目标评测集或填写新建评测集名称", code="INVALID_DATASET")

    case_input = (payload.get("input") or row.query_preview or "").strip()
    if not case_input:
        raise BadRequestError("用例输入问题不能为空", code="INVALID_CASE_INPUT")
    case_expected = (payload.get("expected") or row.response_preview or "").strip()
    case_cat = (payload.get("category") or "线上回归").strip()[:80]
    context_hint = (payload.get("context_hint") or "").strip()[:2000]
    tags = [str(t).strip()[:40] for t in (payload.get("tags") or ["from-trace"]) if str(t).strip()]
    if "from-trace" not in tags:
        tags.append("from-trace")

    new_case = {
        "id": f"case-{uuid.uuid4().hex[:8]}",
        "category": case_cat,
        "input": case_input,
        "expected": case_expected,
        "context_hint": context_hint or f"来源追踪 tr-{row.id} · 模型 {row.model}",
        "tags": tags,
    }

    if dataset_id:
        ds = (
            await db.execute(select(EvalDataset).where(EvalDataset.id == dataset_id))
        ).scalar_one_or_none()
        if not ds:
            raise NotFoundError("目标评测集不存在", code="DATASET_NOT_FOUND")
        existing = list(ds.cases) if isinstance(ds.cases, list) else []
        ds.cases = [*existing, new_case]
        await db.commit()
        await db.refresh(ds)
        return {
            "dataset_id": ds.id,
            "dataset_name": ds.name,
            "case": new_case,
            "case_count": len(ds.cases),
            "created_dataset": False,
        }

    ds = EvalDataset(
        id=str(uuid.uuid4()),
        name=new_name[:160],
        description=f"由线上调用追踪（起始 tr-{row.id}）沉淀的回归评测集",
        tags=["from-trace"],
        default_kb_ids=[],
        cases=[new_case],
        created_by=user.get("display_name") or user.get("username") or "",
    )
    db.add(ds)
    await db.commit()
    await db.refresh(ds)
    return {
        "dataset_id": ds.id,
        "dataset_name": ds.name,
        "case": new_case,
        "case_count": 1,
        "created_dataset": True,
    }


async def export_traces(
    db: AsyncSession,
    *,
    fmt: str = "csv",
    limit: int = 2000,
    **filters: Any,
) -> tuple[bytes, str, str]:
    safe_limit = max(1, min(5000, int(limit)))
    stmt = _apply_trace_base_stmt(
        select(LlmUsageLog),
        q=filters.get("q", ""),
        mode=filters.get("mode", ""),
        model=filters.get("model", ""),
        username=filters.get("username", ""),
        api_key_id=filters.get("api_key_id", ""),
        source=filters.get("source", ""),
        conversation_id=filters.get("conversation_id", ""),
        request_id=filters.get("request_id", ""),
        days=filters.get("days"),
        start_time=filters.get("start_time", ""),
        end_time=filters.get("end_time", ""),
    )
    status = filters.get("status", "")
    if status and status != "all":
        stmt = stmt.where(LlmUsageLog.status == status)
    min_lat = filters.get("min_latency_ms")
    if min_lat is not None and int(min_lat) > 0:
        stmt = stmt.where(LlmUsageLog.latency_ms >= int(min_lat))
    has_tools = filters.get("has_tools")
    if has_tools is True:
        stmt = stmt.where(LlmUsageLog.tool_calls_count > 0)
    elif has_tools is False:
        stmt = stmt.where(LlmUsageLog.tool_calls_count == 0)

    rows = (
        await db.execute(stmt.order_by(LlmUsageLog.created_at.desc()).limit(safe_limit))
    ).scalars().all()
    key_ids = list({r.api_key_id for r in rows if r.api_key_id})
    key_meta = await _load_api_key_meta_map(db, key_ids)
    items = [_serialize_trace_item(r, key_meta) for r in rows]

    stamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
    if (fmt or "csv").lower() == "jsonl":
        lines = [json.dumps(item, ensure_ascii=False) for item in items]
        return ("\n".join(lines).encode("utf-8"), "application/x-ndjson", f"traces_{stamp}.jsonl")

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "trace_id",
            "timestamp",
            "request_id",
            "username",
            "api_key_name",
            "mode",
            "model",
            "status",
            "prompt_tokens",
            "completion_tokens",
            "total_tokens",
            "cost_usd",
            "ttft_ms",
            "latency_ms",
            "tool_calls_count",
            "query_preview",
            "error_message",
        ]
    )
    for item in items:
        writer.writerow(
            [
                item["id"],
                item["timestamp"],
                item["request_id"],
                item["username"],
                item["api_key_name"] or "",
                item["mode"],
                item["model"],
                item["status"],
                item["prompt_tokens"],
                item["completion_tokens"],
                item["total_tokens"],
                item["cost_usd"],
                item["ttft_ms"],
                item["latency_ms"],
                item["tool_calls_count"],
                item["query_preview"],
                item["error_message"],
            ]
        )
    return (
        buf.getvalue().encode("utf-8-sig"),
        "text/csv; charset=utf-8",
        f"traces_{stamp}.csv",
    )


async def export_audit_logs(
    db: AsyncSession,
    *,
    fmt: str = "csv",
    limit: int = 2000,
    **filters: Any,
) -> tuple[bytes, str, str]:
    safe_limit = max(1, min(5000, int(limit)))
    rows = (
        await db.execute(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(5000))
    ).scalars().all()
    base_items = _apply_audit_base_filters(
        list(rows),
        q=filters.get("q", ""),
        action=filters.get("action", ""),
        username=filters.get("username", ""),
        resource_type=filters.get("resource_type", ""),
        ip_address=filters.get("ip_address", ""),
        request_id=filters.get("request_id", ""),
        days=filters.get("days"),
        start_time=filters.get("start_time", ""),
        end_time=filters.get("end_time", ""),
    )
    cat_v = filters.get("category", "")
    risk_v = (filters.get("risk", "") or "").lower()
    items = [
        item
        for item in base_items
        if (not cat_v or cat_v == "all" or item["category"] == cat_v)
        and (not risk_v or risk_v == "all" or item["risk"] == risk_v)
    ][:safe_limit]

    stamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
    if (fmt or "csv").lower() == "jsonl":
        lines = [json.dumps(item, ensure_ascii=False) for item in items]
        return ("\n".join(lines).encode("utf-8"), "application/x-ndjson", f"audit_logs_{stamp}.jsonl")

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "id",
            "created_at",
            "request_id",
            "username",
            "category_label",
            "risk",
            "action",
            "action_label",
            "resource_type",
            "resource_id",
            "ip_address",
            "detail_json",
        ]
    )
    for item in items:
        writer.writerow(
            [
                item["id"],
                item["created_at"],
                item["request_id"],
                item["username"],
                item["category_label"],
                item["risk"],
                item["action"],
                item["action_label"],
                item["resource_type"],
                item["resource_id"],
                item["ip_address"],
                json.dumps(item["detail"], ensure_ascii=False),
            ]
        )
    return (
        buf.getvalue().encode("utf-8-sig"),
        "text/csv; charset=utf-8",
        f"audit_logs_{stamp}.csv",
    )


async def cleanup_telemetry_logs(
    db: AsyncSession,
    *,
    target: str,
    older_than_days: int,
    status_filter: str = "all",
    actor_user: dict[str, Any],
    request: Request | None = None,
) -> dict[str, Any]:
    days = max(7, int(older_than_days))
    cutoff = datetime.now(UTC) - timedelta(days=days)
    deleted_traces = 0
    deleted_audits = 0

    if target in ("traces", "both"):
        del_t = delete(LlmUsageLog).where(LlmUsageLog.created_at < cutoff)
        if status_filter == "error_only":
            del_t = del_t.where(LlmUsageLog.status != "ok")
        res_t = await db.execute(del_t)
        deleted_traces = int(res_t.rowcount or 0)

    if target in ("audit_logs", "both"):
        res_a = await db.execute(delete(AuditLog).where(AuditLog.created_at < cutoff))
        deleted_audits = int(res_a.rowcount or 0)

    await db.commit()
    await record_audit(
        db,
        action="audit.cleanup",
        user=actor_user,
        resource_type="audit_log" if target == "audit_logs" else "llm_usage_log",
        resource_id=target,
        detail={
            "target": target,
            "older_than_days": days,
            "status_filter": status_filter,
            "deleted_traces": deleted_traces,
            "deleted_audits": deleted_audits,
            "cutoff": cutoff.isoformat(),
        },
        request=request,
    )
    return {
        "target": target,
        "older_than_days": days,
        "cutoff": cutoff.isoformat(),
        "deleted_traces": deleted_traces,
        "deleted_audits": deleted_audits,
    }
