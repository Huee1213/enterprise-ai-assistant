"""Usage analytics, run-rate forecasting, 4-tier quota enforcement, model pricing, and exports."""

from __future__ import annotations

import csv
import io
import json
import math
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import BadRequestError, NotFoundError, TooManyRequestsError
from app.models.audit import LlmUsageLog
from app.models.platform import ApiKey, DepartmentQuota, ModelPricingRule
from app.models.user import User

DEFAULT_FALLBACK_INPUT_PER_M = 0.50
DEFAULT_FALLBACK_OUTPUT_PER_M = 2.00

# (model_pattern, display_name, provider, input_price_per_m, output_price_per_m)
BUILTIN_MODEL_PRICING: list[tuple[str, str, str, float, float]] = [
    # OpenAI
    ("gpt-5", "GPT-5", "openai", 1.25, 10.00),
    ("gpt-5-mini", "GPT-5 Mini", "openai", 0.25, 2.00),
    ("gpt-5-nano", "GPT-5 Nano", "openai", 0.05, 0.40),
    ("gpt-4.1", "GPT-4.1", "openai", 2.00, 8.00),
    ("gpt-4.1-mini", "GPT-4.1 Mini", "openai", 0.40, 1.60),
    ("gpt-4.1-nano", "GPT-4.1 Nano", "openai", 0.10, 0.40),
    ("gpt-4o", "GPT-4o", "openai", 2.50, 10.00),
    ("gpt-4o-mini", "GPT-4o Mini", "openai", 0.15, 0.60),
    ("o3", "o3", "openai", 2.00, 8.00),
    ("o3-mini", "o3-mini", "openai", 1.10, 4.40),
    ("o4-mini", "o4-mini", "openai", 1.10, 4.40),
    # Anthropic
    ("claude-opus-4", "Claude Opus 4", "anthropic", 15.00, 75.00),
    ("claude-sonnet-4", "Claude Sonnet 4", "anthropic", 3.00, 15.00),
    ("claude-3-7-sonnet", "Claude 3.7 Sonnet", "anthropic", 3.00, 15.00),
    ("claude-3-5-sonnet", "Claude 3.5 Sonnet", "anthropic", 3.00, 15.00),
    ("claude-3-5-haiku", "Claude 3.5 Haiku", "anthropic", 0.80, 4.00),
    ("claude-opus", "Claude Opus", "anthropic", 15.00, 75.00),
    ("claude-sonnet", "Claude Sonnet", "anthropic", 3.00, 15.00),
    ("claude-haiku", "Claude Haiku", "anthropic", 0.80, 4.00),
    # Google
    ("gemini-2.5-pro", "Gemini 2.5 Pro", "google", 1.25, 10.00),
    ("gemini-2.5-flash", "Gemini 2.5 Flash", "google", 0.30, 2.50),
    ("gemini-2.5-flash-lite", "Gemini 2.5 Flash-Lite", "google", 0.10, 0.40),
    ("gemini-3.1-flash-lite", "Gemini 3.1 Flash-Lite", "google", 0.25, 1.50),
    ("gemini-2.0-flash", "Gemini 2.0 Flash", "google", 0.10, 0.40),
    # DeepSeek
    ("deepseek-r1", "DeepSeek R1", "deepseek", 0.55, 2.19),
    ("deepseek-reasoner", "DeepSeek Reasoner", "deepseek", 0.55, 2.19),
    ("deepseek-v3.2", "DeepSeek V3.2", "deepseek", 0.26, 0.38),
    ("deepseek-v3", "DeepSeek V3", "deepseek", 0.27, 1.10),
    ("deepseek-chat", "DeepSeek Chat", "deepseek", 0.26, 0.38),
    # Qwen / GLM / Local
    ("qwen-max", "Qwen Max", "qwen", 1.60, 6.40),
    ("qwen-plus", "Qwen Plus", "qwen", 0.40, 1.20),
    ("qwen-turbo", "Qwen Turbo", "qwen", 0.05, 0.20),
    ("qwen2.5", "Qwen 2.5", "qwen", 0.30, 0.90),
    ("glm-4", "GLM-4", "zhipu", 0.70, 0.70),
    ("ollama/", "Ollama 本地模型", "ollama", 0.0, 0.0),
    ("llama", "Llama 本地模型", "ollama", 0.0, 0.0),
]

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

_pricing_cache: list[dict[str, Any]] | None = None


def invalidate_pricing_cache() -> None:
    global _pricing_cache
    _pricing_cache = None


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _normalize_dept(raw: str | None) -> str:
    val = (raw or "").strip()
    return val if val else "默认部门"


def _calc_delta_pct(curr: float, prev: float) -> float | None:
    if prev <= 0:
        return None
    return round(((curr - prev) / prev) * 100, 1)


def _pct(used: float, limit: float | None) -> int | None:
    if limit is None or limit <= 0:
        return None
    return min(100, round((used / limit) * 100))


def _raw_ratio(used: float, limit: float | None) -> float | None:
    if limit is None or limit <= 0:
        return None
    return round((used / limit) * 100, 1)


def _quota_status(
    used_tokens: int,
    token_limit: int | None,
    used_cost: float = 0.0,
    budget_limit: float | None = None,
    alert_threshold: int = 80,
) -> str:
    has_token = token_limit is not None and token_limit > 0
    has_budget = budget_limit is not None and budget_limit > 0
    if not has_token and not has_budget:
        return "unlimited"
    threshold = max(50, min(99, int(alert_threshold or 80)))
    exceeded = (has_token and used_tokens >= int(token_limit or 0)) or (
        has_budget and used_cost >= float(budget_limit or 0)
    )
    if exceeded:
        return "exceeded"
    token_pct = (used_tokens / int(token_limit)) * 100 if has_token and token_limit else 0.0
    budget_pct = (used_cost / float(budget_limit)) * 100 if has_budget and budget_limit else 0.0
    if max(token_pct, budget_pct) >= threshold:
        return "warning"
    return "normal"


def _serialize_pricing_rule(r: ModelPricingRule) -> dict[str, Any]:
    return {
        "id": r.id,
        "model_pattern": r.model_pattern,
        "display_name": r.display_name or r.model_pattern,
        "provider": r.provider or "",
        "input_price_per_m": float(r.input_price_per_m or 0.0),
        "output_price_per_m": float(r.output_price_per_m or 0.0),
        "enabled": bool(r.enabled),
        "updated_by": r.updated_by or "",
        "updated_at": r.updated_at.isoformat() if r.updated_at else "",
    }


async def _load_custom_pricing_rules(
    db: AsyncSession, *, use_cache: bool = True
) -> list[dict[str, Any]]:
    global _pricing_cache
    if use_cache and _pricing_cache is not None and not settings.testing:
        return list(_pricing_cache)
    rows = (
        await db.execute(select(ModelPricingRule).order_by(ModelPricingRule.model_pattern.asc()))
    ).scalars().all()
    rules = [_serialize_pricing_rule(r) for r in rows]
    if not settings.testing:
        _pricing_cache = list(rules)
    return rules


def resolve_model_pricing(
    model: str, custom_rules: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    model_l = (model or "").strip().lower()
    active_custom = [r for r in (custom_rules or []) if r.get("enabled", True)]

    # 1. Custom rules: exact match first, then longest substring match
    for r in active_custom:
        pat = str(r.get("model_pattern") or "").strip().lower()
        if pat and model_l == pat:
            return {
                "input_price_per_m": float(r.get("input_price_per_m") or 0.0),
                "output_price_per_m": float(r.get("output_price_per_m") or 0.0),
                "source": "custom",
                "matched_pattern": pat,
                "display_name": str(r.get("display_name") or pat),
                "provider": str(r.get("provider") or ""),
                "rule_id": r.get("id"),
            }
    best_custom: tuple[int, dict[str, Any]] | None = None
    for r in active_custom:
        pat = str(r.get("model_pattern") or "").strip().lower()
        if pat and pat in model_l and (best_custom is None or len(pat) > best_custom[0]):
            best_custom = (len(pat), r)
    if best_custom is not None:
        r = best_custom[1]
        pat = str(r.get("model_pattern") or "").strip().lower()
        return {
            "input_price_per_m": float(r.get("input_price_per_m") or 0.0),
            "output_price_per_m": float(r.get("output_price_per_m") or 0.0),
            "source": "custom",
            "matched_pattern": pat,
            "display_name": str(r.get("display_name") or pat),
            "provider": str(r.get("provider") or ""),
            "rule_id": r.get("id"),
        }

    # 2. Built-in catalog: exact match first, then local prefixes (ollama/, local/), then longest substring match
    for pat, display_name, provider, in_rate, out_rate in BUILTIN_MODEL_PRICING:
        if model_l == pat:
            return {
                "input_price_per_m": in_rate,
                "output_price_per_m": out_rate,
                "source": "builtin",
                "matched_pattern": pat,
                "display_name": display_name,
                "provider": provider,
                "rule_id": None,
            }
    if model_l.startswith("ollama/") or model_l.startswith("local/"):
        prefix = "ollama/" if model_l.startswith("ollama/") else "local/"
        return {
            "input_price_per_m": 0.0,
            "output_price_per_m": 0.0,
            "source": "builtin",
            "matched_pattern": prefix,
            "display_name": model or "本地模型",
            "provider": "ollama" if prefix == "ollama/" else "local",
            "rule_id": None,
        }
    best_builtin: tuple[int, tuple[str, str, str, float, float]] | None = None
    for entry in BUILTIN_MODEL_PRICING:
        pat = entry[0]
        if pat in model_l and (best_builtin is None or len(pat) > best_builtin[0]):
            best_builtin = (len(pat), entry)
    if best_builtin is not None:
        pat, display_name, provider, in_rate, out_rate = best_builtin[1]
        return {
            "input_price_per_m": in_rate,
            "output_price_per_m": out_rate,
            "source": "builtin",
            "matched_pattern": pat,
            "display_name": display_name,
            "provider": provider,
            "rule_id": None,
        }

    # 3. Fallback default
    return {
        "input_price_per_m": DEFAULT_FALLBACK_INPUT_PER_M,
        "output_price_per_m": DEFAULT_FALLBACK_OUTPUT_PER_M,
        "source": "default",
        "matched_pattern": "",
        "display_name": model or "默认兜底单价",
        "provider": "",
        "rule_id": None,
    }


def estimate_cost_usd_micros(
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    custom_rules: list[dict[str, Any]] | None = None,
) -> int:
    total = int(prompt_tokens or 0) + int(completion_tokens or 0)
    if total <= 0:
        return 0
    resolved = resolve_model_pricing(model, custom_rules)
    in_rate = float(resolved["input_price_per_m"] or 0.0)
    out_rate = float(resolved["output_price_per_m"] or 0.0)
    if in_rate <= 0.0 and out_rate <= 0.0:
        return 0
    # $1 / 1M tokens == 1 micro-dollar per token
    return max(1, round(int(prompt_tokens or 0) * in_rate + int(completion_tokens or 0) * out_rate))


async def estimate_cost_usd_micros_async(
    db: AsyncSession, model: str, prompt_tokens: int, completion_tokens: int
) -> int:
    custom_rules = await _load_custom_pricing_rules(db)
    return estimate_cost_usd_micros(model, prompt_tokens, completion_tokens, custom_rules)


async def list_model_pricing(db: AsyncSession) -> dict[str, Any]:
    custom_rules = await _load_custom_pricing_rules(db, use_cache=False)
    cutoff_30d = datetime.now(UTC) - timedelta(days=30)
    logs_30d = (
        await db.execute(select(LlmUsageLog).where(LlmUsageLog.created_at >= cutoff_30d))
    ).scalars().all()

    model_usage: dict[str, dict[str, Any]] = {}
    for r in logs_30d:
        m = (r.model or "").strip()
        if not m:
            continue
        bucket = model_usage.setdefault(
            m.lower(),
            {"model": m, "tokens": 0, "requests": 0, "cost_micros": 0},
        )
        bucket["tokens"] += int(r.total_tokens or 0)
        bucket["requests"] += 1
        bucket["cost_micros"] += int(r.cost_usd_micros or 0)

    custom_by_pat = {r["model_pattern"].lower(): r for r in custom_rules}
    builtin_by_pat = {entry[0]: entry for entry in BUILTIN_MODEL_PRICING}
    items: list[dict[str, Any]] = []
    seen_patterns: set[str] = set()

    # 1. Custom rules first
    for r in custom_rules:
        pat = r["model_pattern"].lower()
        seen_patterns.add(pat)
        usage = model_usage.get(pat, {})
        items.append(
            {
                "key": f"custom:{r['id']}",
                "rule_id": r["id"],
                "model_pattern": r["model_pattern"],
                "display_name": r["display_name"],
                "provider": r["provider"],
                "input_price_per_m": r["input_price_per_m"],
                "output_price_per_m": r["output_price_per_m"],
                "enabled": r["enabled"],
                "source": "custom",
                "is_override": pat in builtin_by_pat,
                "updated_by": r["updated_by"],
                "updated_at": r["updated_at"],
                "tokens_30d": int(usage.get("tokens", 0)),
                "requests_30d": int(usage.get("requests", 0)),
                "cost_usd_30d": round(int(usage.get("cost_micros", 0)) / 1_000_000, 4),
            }
        )

    # 2. Built-in entries (indicate if overridden by a custom rule)
    for pat, display_name, provider, in_rate, out_rate in BUILTIN_MODEL_PRICING:
        if pat in seen_patterns:
            # Also skip duplicating exact overridden entries; custom row carries is_override=True
            continue
        seen_patterns.add(pat)
        usage = model_usage.get(pat, {})
        items.append(
            {
                "key": f"builtin:{pat}",
                "rule_id": None,
                "model_pattern": pat,
                "display_name": display_name,
                "provider": provider,
                "input_price_per_m": in_rate,
                "output_price_per_m": out_rate,
                "enabled": True,
                "source": "builtin",
                "is_override": pat in custom_by_pat,
                "updated_by": "内置目录",
                "updated_at": "",
                "tokens_30d": int(usage.get("tokens", 0)),
                "requests_30d": int(usage.get("requests", 0)),
                "cost_usd_30d": round(int(usage.get("cost_micros", 0)) / 1_000_000, 4),
            }
        )

    # 3. Observed models not matching an exact entry above
    for m_l, usage in model_usage.items():
        if m_l in seen_patterns:
            continue
        resolved = resolve_model_pricing(usage["model"], custom_rules)
        items.append(
            {
                "key": f"observed:{m_l}",
                "rule_id": None,
                "model_pattern": usage["model"],
                "display_name": usage["model"],
                "provider": resolved["provider"],
                "input_price_per_m": resolved["input_price_per_m"],
                "output_price_per_m": resolved["output_price_per_m"],
                "enabled": True,
                "source": resolved["source"],
                "is_override": False,
                "matched_pattern": resolved["matched_pattern"],
                "observed_only": True,
                "updated_by": "",
                "updated_at": "",
                "tokens_30d": int(usage["tokens"]),
                "requests_30d": int(usage["requests"]),
                "cost_usd_30d": round(int(usage["cost_micros"]) / 1_000_000, 4),
            }
        )

    return {
        "fallback": {
            "input_price_per_m": DEFAULT_FALLBACK_INPUT_PER_M,
            "output_price_per_m": DEFAULT_FALLBACK_OUTPUT_PER_M,
        },
        "custom_count": len(custom_rules),
        "builtin_count": len(BUILTIN_MODEL_PRICING),
        "items": items,
    }


async def upsert_model_pricing(
    db: AsyncSession, payload: dict[str, Any], actor_user: dict[str, Any]
) -> dict[str, Any]:
    from app.services import config_service

    pat = str(payload.get("model_pattern") or "").strip().lower()
    if not pat:
        raise BadRequestError("模型匹配模式不能为空", code="INVALID_MODEL_PATTERN")
    if len(pat) > 120:
        raise BadRequestError("模型匹配模式长度不能超过 120 字符", code="INVALID_MODEL_PATTERN")
    in_price = float(payload.get("input_price_per_m") if payload.get("input_price_per_m") is not None else 0.0)
    out_price = float(
        payload.get("output_price_per_m") if payload.get("output_price_per_m") is not None else 0.0
    )
    if in_price < 0 or out_price < 0:
        raise BadRequestError("模型单价不能为负数", code="INVALID_MODEL_PRICE")

    existing = (
        await db.execute(select(ModelPricingRule).where(ModelPricingRule.model_pattern == pat))
    ).scalar_one_or_none()
    actor_name = str(actor_user.get("username") or "")
    display_name = str(payload.get("display_name") or "").strip()[:120] or pat
    provider = str(payload.get("provider") or "").strip()[:40]
    enabled = bool(payload.get("enabled", True))

    if existing:
        existing.display_name = display_name
        existing.provider = provider
        existing.input_price_per_m = in_price
        existing.output_price_per_m = out_price
        existing.enabled = enabled
        existing.updated_by = actor_name
        rule = existing
    else:
        rule = ModelPricingRule(
            id=f"mp-{uuid.uuid4().hex[:10]}",
            model_pattern=pat,
            display_name=display_name,
            provider=provider,
            input_price_per_m=in_price,
            output_price_per_m=out_price,
            enabled=enabled,
            updated_by=actor_name,
        )
        db.add(rule)

    await db.commit()
    await db.refresh(rule)
    invalidate_pricing_cache()
    await config_service.broadcast_config_invalidation()
    return _serialize_pricing_rule(rule)


async def delete_model_pricing(db: AsyncSession, rule_id: str) -> dict[str, Any]:
    from app.services import config_service

    rule = (
        await db.execute(select(ModelPricingRule).where(ModelPricingRule.id == rule_id))
    ).scalar_one_or_none()
    if not rule:
        raise NotFoundError("模型定价规则不存在", code="PRICING_RULE_NOT_FOUND")
    deleted_pattern = rule.model_pattern
    await db.delete(rule)
    await db.commit()
    invalidate_pricing_cache()
    await config_service.broadcast_config_invalidation()
    return {"status": "deleted", "id": rule_id, "model_pattern": deleted_pattern}


async def recalculate_historical_costs(
    db: AsyncSession,
    *,
    days: int | None = 30,
    model: str = "",
    dry_run: bool = False,
) -> dict[str, Any]:
    custom_rules = await _load_custom_pricing_rules(db, use_cache=False)
    stmt = select(LlmUsageLog)
    if days is not None and int(days) > 0:
        cutoff = datetime.now(UTC) - timedelta(days=int(days))
        stmt = stmt.where(LlmUsageLog.created_at >= cutoff)
    model_filter = (model or "").strip()
    if model_filter:
        stmt = stmt.where(LlmUsageLog.model.ilike(f"%{model_filter}%"))

    rows = (await db.execute(stmt)).scalars().all()
    prev_micros = 0
    new_micros_total = 0
    updated_rows = 0

    for r in rows:
        old_val = int(r.cost_usd_micros or 0)
        new_val = estimate_cost_usd_micros(
            r.model, r.prompt_tokens, r.completion_tokens, custom_rules
        )
        prev_micros += old_val
        new_micros_total += new_val
        if new_val != old_val:
            updated_rows += 1
            if not dry_run:
                r.cost_usd_micros = new_val

    if not dry_run and updated_rows > 0:
        await db.commit()

    return {
        "matched_rows": len(rows),
        "updated_rows": updated_rows,
        "previous_cost_usd": round(prev_micros / 1_000_000, 6),
        "new_cost_usd": round(new_micros_total / 1_000_000, 6),
        "delta_cost_usd": round((new_micros_total - prev_micros) / 1_000_000, 6),
        "dry_run": bool(dry_run),
        "days": days,
        "model": model_filter,
    }


# ── 4-Tier Quota Enforcement ──────────────────────────────────────────────


async def check_department_quota(db: AsyncSession, user_id: str) -> None:
    if not user_id:
        return
    user_row = (await db.execute(select(User.department).where(User.id == user_id))).one_or_none()
    if not user_row:
        return
    dept = _normalize_dept(user_row[0])
    policy = (
        await db.execute(select(DepartmentQuota).where(DepartmentQuota.department == dept))
    ).scalar_one_or_none()
    if not policy or not policy.quota_enforce:
        return

    dept_users = (await db.execute(select(User.id, User.department))).all()
    dept_user_ids = [str(uid) for uid, udept in dept_users if _normalize_dept(udept) == dept]
    if not dept_user_ids:
        return

    cutoff_30d = datetime.now(UTC) - timedelta(days=30)
    logs = (
        await db.execute(
            select(LlmUsageLog.total_tokens, LlmUsageLog.cost_usd_micros).where(
                LlmUsageLog.user_id.in_(dept_user_ids),
                LlmUsageLog.created_at >= cutoff_30d,
            )
        )
    ).all()
    used_tokens = sum(int(t or 0) for t, _ in logs)
    used_cost = sum(int(c or 0) for _, c in logs) / 1_000_000

    if policy.monthly_token_quota is not None and used_tokens >= int(policy.monthly_token_quota):
        raise TooManyRequestsError(
            f"部门「{dept}」近 30 日 Token 用量（{used_tokens:,}）已达配额上限（{int(policy.monthly_token_quota):,}），请联系管理员调整",
            code="DEPARTMENT_QUOTA_EXCEEDED",
        )
    if policy.monthly_budget_usd is not None and used_cost >= float(policy.monthly_budget_usd):
        raise TooManyRequestsError(
            f"部门「{dept}」近 30 日估算费用（${used_cost:.2f}）已达月度预算上限（${float(policy.monthly_budget_usd):.2f}），请联系管理员调整",
            code="DEPARTMENT_BUDGET_EXCEEDED",
        )


async def check_workspace_quota(db: AsyncSession, user_id: str) -> None:
    from app.services import workspace_service

    ws = await workspace_service.get_effective_workspace(db, user_id or None)
    if not ws.quota_enforce:
        return

    cutoff_30d = datetime.now(UTC) - timedelta(days=30)
    logs = (
        await db.execute(
            select(LlmUsageLog.total_tokens, LlmUsageLog.cost_usd_micros).where(
                LlmUsageLog.created_at >= cutoff_30d
            )
        )
    ).all()
    used_tokens = sum(int(t or 0) for t, _ in logs)
    used_cost = sum(int(c or 0) for _, c in logs) / 1_000_000

    if ws.monthly_token_quota and used_tokens >= int(ws.monthly_token_quota):
        raise TooManyRequestsError(
            f"工作空间「{ws.name}」近 30 日 Token 用量（{used_tokens:,}）已达空间配额上限（{int(ws.monthly_token_quota):,}）",
            code="WORKSPACE_QUOTA_EXCEEDED",
        )
    if ws.monthly_budget_usd is not None and used_cost >= float(ws.monthly_budget_usd):
        raise TooManyRequestsError(
            f"工作空间「{ws.name}」近 30 日估算费用（${used_cost:.2f}）已达月度预算上限（${float(ws.monthly_budget_usd):.2f}）",
            code="WORKSPACE_BUDGET_EXCEEDED",
        )


async def enforce_all_quotas(db: AsyncSession, current_user: dict[str, Any]) -> None:
    from app.services import api_key_service, user_service

    # 1. API Key quota (always enforced, even for super_admin)
    await api_key_service.check_api_key_token_quota(db, current_user.get("api_key_id"))
    role = str(current_user.get("role") or "employee")
    if role == "super_admin":
        return
    user_id = str(current_user.get("user_id") or current_user.get("id") or "")
    # 2. Personal quota
    await user_service.check_user_token_quota(db, user_id, role)
    # 3. Department quota & budget
    await check_department_quota(db, user_id)
    # 4. Workspace quota & budget
    await check_workspace_quota(db, user_id)


# ── Department Quota CRUD ─────────────────────────────────────────────────


def _serialize_dept_policy(p: DepartmentQuota) -> dict[str, Any]:
    return {
        "id": p.id,
        "department": p.department,
        "monthly_token_quota": int(p.monthly_token_quota) if p.monthly_token_quota is not None else None,
        "monthly_budget_usd": float(p.monthly_budget_usd) if p.monthly_budget_usd is not None else None,
        "quota_enforce": bool(p.quota_enforce),
        "alert_threshold": int(p.alert_threshold or 80),
        "note": p.note or "",
        "updated_by": p.updated_by or "",
        "updated_at": p.updated_at.isoformat() if p.updated_at else "",
    }


async def upsert_department_quota(
    db: AsyncSession, payload: dict[str, Any], actor_user: dict[str, Any]
) -> dict[str, Any]:
    dept = _normalize_dept(payload.get("department"))
    if not payload.get("department") or not str(payload.get("department")).strip():
        raise BadRequestError("部门名称不能为空", code="INVALID_DEPARTMENT")

    existing = (
        await db.execute(select(DepartmentQuota).where(DepartmentQuota.department == dept))
    ).scalar_one_or_none()
    actor_name = str(actor_user.get("username") or "")

    token_quota = payload.get("monthly_token_quota")
    clear_token = bool(payload.get("clear_monthly_token_quota"))
    budget_usd = payload.get("monthly_budget_usd")
    clear_budget = bool(payload.get("clear_monthly_budget_usd"))
    enforce = bool(payload.get("quota_enforce", False))
    threshold = max(50, min(99, int(payload.get("alert_threshold") or 80)))
    note = str(payload.get("note") or "").strip()[:240]

    if existing:
        if clear_token:
            existing.monthly_token_quota = None
        elif token_quota is not None:
            existing.monthly_token_quota = int(token_quota)
        if clear_budget:
            existing.monthly_budget_usd = None
        elif budget_usd is not None:
            existing.monthly_budget_usd = float(budget_usd)
        existing.quota_enforce = (
            enforce
            if (existing.monthly_token_quota is not None or existing.monthly_budget_usd is not None)
            else False
        )
        existing.alert_threshold = threshold
        existing.note = note
        existing.updated_by = actor_name
        policy = existing
    else:
        final_token = None if clear_token else (int(token_quota) if token_quota is not None else None)
        final_budget = (
            None if clear_budget else (float(budget_usd) if budget_usd is not None else None)
        )
        policy = DepartmentQuota(
            id=f"dq-{uuid.uuid4().hex[:10]}",
            department=dept,
            monthly_token_quota=final_token,
            monthly_budget_usd=final_budget,
            quota_enforce=(
                enforce if (final_token is not None or final_budget is not None) else False
            ),
            alert_threshold=threshold,
            note=note,
            updated_by=actor_name,
        )
        db.add(policy)

    await db.commit()
    await db.refresh(policy)
    return _serialize_dept_policy(policy)


async def delete_department_quota(db: AsyncSession, department: str) -> dict[str, Any]:
    dept = _normalize_dept(department)
    policy = (
        await db.execute(select(DepartmentQuota).where(DepartmentQuota.department == dept))
    ).scalar_one_or_none()
    if not policy:
        raise NotFoundError(f"部门「{dept}」的配额策略不存在", code="DEPARTMENT_QUOTA_NOT_FOUND")
    await db.delete(policy)
    await db.commit()
    return {"status": "deleted", "department": dept}


# ── Date Window Resolution ────────────────────────────────────────────────


def _parse_date_utc(raw: str | None) -> datetime | None:
    val = (raw or "").strip()
    if not val:
        return None
    try:
        if len(val) == 10:
            dt = datetime.strptime(val, "%Y-%m-%d").replace(tzinfo=UTC)
            return dt
        return _ensure_utc(datetime.fromisoformat(val.replace("Z", "+00:00")))
    except ValueError:
        return None


def _resolve_date_window(
    days: int, start_date: str = "", end_date: str = ""
) -> tuple[datetime, datetime, int]:
    now = datetime.now(UTC)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    sd = _parse_date_utc(start_date)
    ed = _parse_date_utc(end_date)

    if sd is not None and ed is not None:
        if ed < sd:
            sd, ed = ed, sd
        ed_end = ed.replace(hour=23, minute=59, second=59, microsecond=999999)
        span_days = max(1, min(90, (ed.date() - sd.date()).days + 1))
        if (ed.date() - sd.date()).days + 1 > 90:
            sd = (ed - timedelta(days=89)).replace(hour=0, minute=0, second=0, microsecond=0)
        return sd, ed_end, span_days

    span_days = max(1, min(90, int(days)))
    start_dt = today_start - timedelta(days=span_days - 1)
    end_dt = today_start.replace(hour=23, minute=59, second=59, microsecond=999999)
    return start_dt, end_dt, span_days


# ── Multi-Dimensional Analytics ───────────────────────────────────────────


async def get_usage_analytics(
    db: AsyncSession,
    *,
    days: int = 14,
    start_date: str = "",
    end_date: str = "",
    model: str = "",
    mode: str = "",
    source: str = "",
    department: str = "",
    username: str = "",
) -> dict[str, Any]:
    start_dt, end_dt, span_days = _resolve_date_window(days, start_date, end_date)
    prev_end_dt = start_dt - timedelta(microseconds=1)
    prev_start_dt = start_dt - timedelta(days=span_days)

    now = datetime.now(UTC)
    cutoff_30d = now - timedelta(days=30)
    earliest = min(prev_start_dt, cutoff_30d)

    all_logs = (
        await db.execute(select(LlmUsageLog).where(LlmUsageLog.created_at >= earliest))
    ).scalars().all()
    users = (await db.execute(select(User))).scalars().all()
    dept_policies = (await db.execute(select(DepartmentQuota))).scalars().all()
    api_keys = (await db.execute(select(ApiKey))).scalars().all()
    custom_rules = await _load_custom_pricing_rules(db)

    from app.services import workspace_service

    active_ws = await workspace_service.get_effective_workspace(db)
    ws_threshold = int(active_ws.quota_alert_threshold or 80)

    user_by_id = {u.id: u for u in users}
    user_by_name = {u.username: u for u in users}
    dept_policy_map = {p.department: p for p in dept_policies}
    api_key_map = {k.id: k for k in api_keys}

    def log_dept(r: LlmUsageLog) -> str:
        u = user_by_id.get(r.user_id or "") or user_by_name.get(r.username or "")
        return _normalize_dept(u.department if u else "")

    # Filters metadata from unfiltered dataset + tables
    model_set = {r.model for r in all_logs if r.model}
    dept_set = {_normalize_dept(u.department) for u in users} | set(dept_policy_map.keys())
    if not dept_set:
        dept_set.add("默认部门")

    # 30-day rolling usage per entity for quota progress bars
    user_30d_tokens: dict[str, int] = {}
    user_30d_cost: dict[str, int] = {}
    dept_30d_tokens: dict[str, int] = {}
    dept_30d_cost: dict[str, int] = {}
    key_30d_tokens: dict[str, int] = {}

    for r in all_logs:
        dt = _ensure_utc(r.created_at)
        if dt is None or dt < cutoff_30d:
            continue
        tok = int(r.total_tokens or 0)
        cost = int(r.cost_usd_micros or 0)
        u_key = r.username or "system"
        user_30d_tokens[u_key] = user_30d_tokens.get(u_key, 0) + tok
        user_30d_cost[u_key] = user_30d_cost.get(u_key, 0) + cost
        d_key = log_dept(r)
        dept_30d_tokens[d_key] = dept_30d_tokens.get(d_key, 0) + tok
        dept_30d_cost[d_key] = dept_30d_cost.get(d_key, 0) + cost
        if r.api_key_id:
            key_30d_tokens[r.api_key_id] = key_30d_tokens.get(r.api_key_id, 0) + tok

    model_f = (model or "").strip().lower()
    mode_f = (mode or "").strip().lower()
    source_f = (source or "").strip().lower()
    dept_f = (department or "").strip()
    user_f = (username or "").strip().lower()

    def matches_filters(r: LlmUsageLog) -> bool:
        if model_f and model_f != "all" and model_f not in (r.model or "").lower():
            return False
        if mode_f and mode_f != "all" and (r.mode or "").lower() != mode_f:
            return False
        if source_f == "api_key" and not r.api_key_id:
            return False
        if source_f == "web" and r.api_key_id:
            return False
        if dept_f and dept_f != "all" and log_dept(r) != dept_f:
            return False
        return not (user_f and user_f not in (r.username or "").lower())

    curr_rows: list[LlmUsageLog] = []
    prev_rows: list[LlmUsageLog] = []
    for r in all_logs:
        dt = _ensure_utc(r.created_at)
        if dt is None or not matches_filters(r):
            continue
        if start_dt <= dt <= end_dt:
            curr_rows.append(r)
        elif prev_start_dt <= dt <= prev_end_dt:
            prev_rows.append(r)

    # Previous period metrics for delta comparison
    prev_tokens = sum(int(r.total_tokens or 0) for r in prev_rows)
    prev_requests = len(prev_rows)
    prev_cost_micros = sum(int(r.cost_usd_micros or 0) for r in prev_rows)
    prev_ttfts = [int(r.ttft_ms) for r in prev_rows if r.ttft_ms]
    prev_avg_ttft = round(sum(prev_ttfts) / len(prev_ttfts)) if prev_ttfts else 0

    daily_map: dict[str, dict[str, Any]] = {}
    for i in range(span_days):
        d = (start_dt + timedelta(days=i)).strftime("%Y-%m-%d")
        daily_map[d] = {
            "date": d,
            "input_tokens": 0,
            "output_tokens": 0,
            "total_tokens": 0,
            "cost_micros": 0,
            "ttft_vals": [],
            "latency_vals": [],
            "requests": 0,
            "ok_requests": 0,
            "error_requests": 0,
        }

    model_map: dict[str, dict[str, Any]] = {}
    mode_map: dict[str, dict[str, Any]] = {}
    source_map: dict[str, dict[str, Any]] = {
        "web": {"source": "web", "label": "Web 工作台", "tokens": 0, "requests": 0, "cost_micros": 0},
        "api_key": {
            "source": "api_key",
            "label": "API 密钥",
            "tokens": 0,
            "requests": 0,
            "cost_micros": 0,
        },
    }
    dept_map: dict[str, dict[str, Any]] = {}
    user_map: dict[str, dict[str, Any]] = {}
    key_map: dict[str, dict[str, Any]] = {}

    total_input = 0
    total_output = 0
    total_cost_micros = 0
    ok_requests = 0
    error_requests = 0
    interrupted_requests = 0
    all_ttft: list[int] = []
    all_latencies: list[int] = []

    for r in curr_rows:
        dt = _ensure_utc(r.created_at)
        if dt is None:
            continue
        p_tok = int(r.prompt_tokens or 0)
        c_tok = int(r.completion_tokens or 0)
        t_tok = int(r.total_tokens or (p_tok + c_tok))
        cost_m = int(r.cost_usd_micros or 0)
        lat = int(r.latency_ms or 0)
        ttft = int(r.ttft_ms or 0)
        is_ok = r.status == "ok"
        is_err = r.status not in ("ok", "interrupted")

        if is_ok:
            ok_requests += 1
        elif r.status == "interrupted":
            interrupted_requests += 1
        else:
            error_requests += 1

        total_input += p_tok
        total_output += c_tok
        total_cost_micros += cost_m
        if ttft:
            all_ttft.append(ttft)
        if lat:
            all_latencies.append(lat)

        d_key = dt.strftime("%Y-%m-%d")
        if d_key in daily_map:
            b = daily_map[d_key]
            b["input_tokens"] += p_tok
            b["output_tokens"] += c_tok
            b["total_tokens"] += t_tok
            b["cost_micros"] += cost_m
            b["requests"] += 1
            if is_ok:
                b["ok_requests"] += 1
            elif is_err:
                b["error_requests"] += 1
            if ttft:
                b["ttft_vals"].append(ttft)
            if lat:
                b["latency_vals"].append(lat)

        m_name = r.model or "unknown"
        mb = model_map.setdefault(
            m_name,
            {
                "name": m_name,
                "tokens": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "requests": 0,
                "error_count": 0,
                "cost_micros": 0,
                "ttft_vals": [],
                "latency_vals": [],
            },
        )
        mb["tokens"] += t_tok
        mb["input_tokens"] += p_tok
        mb["output_tokens"] += c_tok
        mb["requests"] += 1
        if is_err:
            mb["error_count"] += 1
        mb["cost_micros"] += cost_m
        if ttft:
            mb["ttft_vals"].append(ttft)
        if lat:
            mb["latency_vals"].append(lat)

        md = r.mode or "agent"
        mdb = mode_map.setdefault(
            md,
            {
                "mode": md,
                "label": TRACE_MODE_LABELS.get(md, md),
                "tokens": 0,
                "requests": 0,
                "error_count": 0,
                "cost_micros": 0,
            },
        )
        mdb["tokens"] += t_tok
        mdb["requests"] += 1
        if is_err:
            mdb["error_count"] += 1
        mdb["cost_micros"] += cost_m

        src_key = "api_key" if r.api_key_id else "web"
        source_map[src_key]["tokens"] += t_tok
        source_map[src_key]["requests"] += 1
        source_map[src_key]["cost_micros"] += cost_m

        dp = log_dept(r)
        dpb = dept_map.setdefault(
            dp,
            {
                "department": dp,
                "tokens": 0,
                "requests": 0,
                "cost_micros": 0,
                "active_users": set(),
            },
        )
        dpb["tokens"] += t_tok
        dpb["requests"] += 1
        dpb["cost_micros"] += cost_m
        if r.username:
            dpb["active_users"].add(r.username)

        u_name = r.username or "system"
        ub = user_map.setdefault(
            u_name,
            {
                "username": u_name,
                "requests": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "total_tokens": 0,
                "latency_sum": 0,
                "cost_micros": 0,
            },
        )
        ub["requests"] += 1
        ub["input_tokens"] += p_tok
        ub["output_tokens"] += c_tok
        ub["total_tokens"] += t_tok
        ub["latency_sum"] += lat
        ub["cost_micros"] += cost_m

        if r.api_key_id:
            kb = key_map.setdefault(
                r.api_key_id,
                {"api_key_id": r.api_key_id, "tokens": 0, "requests": 0, "cost_micros": 0},
            )
            kb["tokens"] += t_tok
            kb["requests"] += 1
            kb["cost_micros"] += cost_m

    total_tokens = total_input + total_output
    total_requests = len(curr_rows)
    total_cost_usd = round(total_cost_micros / 1_000_000, 4)
    prev_cost_usd = round(prev_cost_micros / 1_000_000, 4)
    avg_ttft_ms = round(sum(all_ttft) / len(all_ttft)) if all_ttft else 0
    lat_sorted = sorted(all_latencies)
    p95_latency_ms = (
        lat_sorted[max(0, int((len(lat_sorted) - 1) * 0.95))] if lat_sorted else 0
    )

    daily_out = []
    for b in daily_map.values():
        lats = sorted(b["latency_vals"])
        p95 = lats[max(0, int((len(lats) - 1) * 0.95))] if lats else 0
        ttfts = b["ttft_vals"]
        reqs = b["requests"]
        daily_out.append(
            {
                "date": b["date"][5:],
                "full_date": b["date"],
                "input_tokens": b["input_tokens"],
                "output_tokens": b["output_tokens"],
                "total_tokens": b["total_tokens"],
                "cost_usd": round(b["cost_micros"] / 1_000_000, 4),
                "ttft_ms": round(sum(ttfts) / len(ttfts)) if ttfts else 0,
                "p95_ms": p95,
                "requests": reqs,
                "ok_requests": b["ok_requests"],
                "error_requests": b["error_requests"],
                "error_rate": round((b["error_requests"] / reqs) * 100, 1) if reqs else 0.0,
            }
        )

    by_model = []
    for v in sorted(model_map.values(), key=lambda x: x["tokens"], reverse=True):
        pricing = resolve_model_pricing(v["name"], custom_rules)
        lats = sorted(v["latency_vals"])
        p95 = lats[max(0, int((len(lats) - 1) * 0.95))] if lats else 0
        ttfts = v["ttft_vals"]
        reqs = v["requests"]
        by_model.append(
            {
                "name": v["name"],
                "tokens": v["tokens"],
                "input_tokens": v["input_tokens"],
                "output_tokens": v["output_tokens"],
                "requests": reqs,
                "error_count": v["error_count"],
                "error_rate": round((v["error_count"] / reqs) * 100, 1) if reqs else 0.0,
                "avg_ttft_ms": round(sum(ttfts) / len(ttfts)) if ttfts else 0,
                "p95_ms": p95,
                "cost_usd": round(v["cost_micros"] / 1_000_000, 4),
                "share_pct": round((v["tokens"] / total_tokens) * 100, 1) if total_tokens else 0.0,
                "pricing_source": pricing["source"],
                "input_price_per_m": pricing["input_price_per_m"],
                "output_price_per_m": pricing["output_price_per_m"],
            }
        )

    by_mode = [
        {
            "mode": v["mode"],
            "label": v["label"],
            "tokens": v["tokens"],
            "requests": v["requests"],
            "cost_usd": round(v["cost_micros"] / 1_000_000, 4),
            "share_pct": round((v["tokens"] / total_tokens) * 100, 1) if total_tokens else 0.0,
            "error_rate": round((v["error_count"] / v["requests"]) * 100, 1)
            if v["requests"]
            else 0.0,
        }
        for v in sorted(mode_map.values(), key=lambda x: x["tokens"], reverse=True)
    ]

    by_source = [
        {
            "source": v["source"],
            "label": v["label"],
            "tokens": v["tokens"],
            "requests": v["requests"],
            "cost_usd": round(v["cost_micros"] / 1_000_000, 4),
            "share_pct": round((v["tokens"] / total_tokens) * 100, 1) if total_tokens else 0.0,
        }
        for v in source_map.values()
        if v["requests"] > 0 or total_requests == 0
    ]

    # Department member counts
    dept_member_count: dict[str, int] = {}
    for u in users:
        d = _normalize_dept(u.department)
        dept_member_count[d] = dept_member_count.get(d, 0) + 1

    all_dept_names = sorted(set(dept_map.keys()) | set(dept_policy_map.keys()))
    by_department = []
    for d in all_dept_names:
        v = dept_map.get(d, {"tokens": 0, "requests": 0, "cost_micros": 0, "active_users": set()})
        if dept_f and dept_f != "all" and d != dept_f:
            continue
        if v["requests"] == 0 and d not in dept_policy_map:
            continue
        pol = dept_policy_map.get(d)
        m_count = dept_member_count.get(d, 0)
        used_30d_t = dept_30d_tokens.get(d, 0)
        used_30d_c = round(dept_30d_cost.get(d, 0) / 1_000_000, 4)
        t_limit = int(pol.monthly_token_quota) if (pol and pol.monthly_token_quota is not None) else None
        b_limit = float(pol.monthly_budget_usd) if (pol and pol.monthly_budget_usd is not None) else None
        thresh = int(pol.alert_threshold or 80) if pol else ws_threshold
        by_department.append(
            {
                "department": d,
                "member_count": m_count,
                "active_members": len(v["active_users"]),
                "tokens": v["tokens"],
                "requests": v["requests"],
                "cost_usd": round(v["cost_micros"] / 1_000_000, 4),
                "share_pct": round((v["tokens"] / total_tokens) * 100, 1) if total_tokens else 0.0,
                "avg_tokens_per_member": round(v["tokens"] / max(1, m_count)) if m_count else 0,
                "monthly_token_quota": t_limit,
                "monthly_budget_usd": b_limit,
                "quota_enforce": bool(pol.quota_enforce) if pol else False,
                "alert_threshold": thresh,
                "quota_percent": _pct(used_30d_t, t_limit),
                "budget_percent": _pct(used_30d_c, b_limit),
                "quota_status": _quota_status(used_30d_t, t_limit, used_30d_c, b_limit, thresh),
            }
        )
    by_department.sort(key=lambda x: (x["tokens"], x["requests"]), reverse=True)

    by_user = []
    for v in sorted(user_map.values(), key=lambda x: x["total_tokens"], reverse=True):
        u = user_by_name.get(v["username"])
        u_tok_30d = user_30d_tokens.get(v["username"], 0)
        u_cost_30d = round(user_30d_cost.get(v["username"], 0) / 1_000_000, 4)
        u_limit = (
            int(u.monthly_token_quota) if (u and u.monthly_token_quota is not None) else None
        )
        by_user.append(
            {
                "user_id": u.id if u else None,
                "username": v["username"],
                "display_name": (u.display_name or u.username) if u else v["username"],
                "department": _normalize_dept(u.department if u else ""),
                "role": u.role if u else "",
                "is_active": bool(u.is_active) if u else True,
                "last_active_at": u.last_login_at.isoformat() if (u and u.last_login_at) else "",
                "requests": v["requests"],
                "input_tokens": v["input_tokens"],
                "output_tokens": v["output_tokens"],
                "total_tokens": v["total_tokens"],
                "avg_latency_ms": round(v["latency_sum"] / v["requests"]) if v["requests"] else 0,
                "cost_usd": round(v["cost_micros"] / 1_000_000, 4),
                "tokens_30d": u_tok_30d,
                "cost_usd_30d": u_cost_30d,
                "monthly_token_quota": u_limit,
                "quota_enforce": bool(u.quota_enforce) if u else False,
                "quota_percent": _pct(u_tok_30d, u_limit),
                "quota_status": _quota_status(u_tok_30d, u_limit, alert_threshold=ws_threshold),
            }
        )

    by_api_key = []
    for v in sorted(key_map.values(), key=lambda x: x["tokens"], reverse=True):
        k = api_key_map.get(v["api_key_id"])
        k_tok_30d = key_30d_tokens.get(v["api_key_id"], 0)
        k_limit = (
            int(k.monthly_token_quota) if (k and k.monthly_token_quota is not None) else None
        )
        by_api_key.append(
            {
                "api_key_id": v["api_key_id"],
                "name": k.name if k else v["api_key_id"],
                "key_prefix": k.key_prefix if k else "",
                "owner_type": k.owner_type if k else "workspace",
                "status": k.status if k else "deleted",
                "tokens": v["tokens"],
                "requests": v["requests"],
                "cost_usd": round(v["cost_micros"] / 1_000_000, 4),
                "tokens_30d": k_tok_30d,
                "monthly_token_quota": k_limit,
                "quota_percent": _pct(k_tok_30d, k_limit),
                "quota_status": _quota_status(k_tok_30d, k_limit, alert_threshold=ws_threshold),
            }
        )

    return {
        "days": span_days,
        "start_date": start_dt.strftime("%Y-%m-%d"),
        "end_date": end_dt.strftime("%Y-%m-%d"),
        "total_tokens": total_tokens,
        "total_input_tokens": total_input,
        "total_output_tokens": total_output,
        "total_requests": total_requests,
        "ok_requests": ok_requests,
        "error_requests": error_requests,
        "interrupted_requests": interrupted_requests,
        "success_rate": round((ok_requests / total_requests) * 100, 1) if total_requests else 0.0,
        "avg_ttft_ms": avg_ttft_ms,
        "p95_latency_ms": p95_latency_ms,
        "total_cost_usd": total_cost_usd,
        "avg_cost_per_request_usd": round(total_cost_usd / total_requests, 6)
        if total_requests
        else 0.0,
        "comparison": {
            "prev_total_tokens": prev_tokens,
            "prev_total_requests": prev_requests,
            "prev_total_cost_usd": prev_cost_usd,
            "prev_avg_ttft_ms": prev_avg_ttft,
            "tokens_delta_pct": _calc_delta_pct(total_tokens, prev_tokens),
            "requests_delta_pct": _calc_delta_pct(total_requests, prev_requests),
            "cost_delta_pct": _calc_delta_pct(total_cost_usd, prev_cost_usd),
            "ttft_delta_pct": _calc_delta_pct(avg_ttft_ms, prev_avg_ttft),
        },
        "daily": daily_out,
        "by_model": by_model,
        "by_mode": by_mode,
        "by_source": by_source,
        "by_department": by_department,
        "by_user": by_user,
        "by_api_key": by_api_key,
        "filters_meta": {
            "models": sorted(model_set),
            "modes": [{"key": k, "label": v} for k, v in TRACE_MODE_LABELS.items()],
            "departments": sorted(dept_set),
        },
    }


# ── 4-Tier Quota Governance & Forecast ────────────────────────────────────


async def get_quota_governance_overview(
    db: AsyncSession, current_user: dict[str, Any]
) -> dict[str, Any]:
    from app.services import workspace_service

    user_id = current_user.get("user_id") or current_user.get("id")
    ws = await workspace_service.get_effective_workspace(db, str(user_id) if user_id else None)
    ws_threshold = max(50, min(99, int(ws.quota_alert_threshold or 80)))

    now = datetime.now(UTC)
    cutoff_30d = now - timedelta(days=30)
    cutoff_7d = now - timedelta(days=7)

    logs_30d = (
        await db.execute(select(LlmUsageLog).where(LlmUsageLog.created_at >= cutoff_30d))
    ).scalars().all()
    users = (await db.execute(select(User).order_by(User.created_at.desc()))).scalars().all()
    dept_policies = (
        await db.execute(select(DepartmentQuota).order_by(DepartmentQuota.department.asc()))
    ).scalars().all()
    api_keys = (
        await db.execute(select(ApiKey).order_by(ApiKey.created_at.desc()))
    ).scalars().all()

    user_by_id = {u.id: u for u in users}
    user_by_name = {u.username: u for u in users}
    policy_map = {p.department: p for p in dept_policies}

    ws_tokens_30d = 0
    ws_cost_micros_30d = 0
    ws_tokens_7d = 0
    ws_cost_micros_7d = 0

    user_tokens: dict[str, int] = {}
    user_cost: dict[str, int] = {}
    user_reqs: dict[str, int] = {}

    dept_tokens: dict[str, int] = {}
    dept_cost: dict[str, int] = {}
    dept_reqs: dict[str, int] = {}

    key_tokens: dict[str, int] = {}
    key_cost: dict[str, int] = {}
    key_reqs: dict[str, int] = {}

    for r in logs_30d:
        tok = int(r.total_tokens or 0)
        cost = int(r.cost_usd_micros or 0)
        ws_tokens_30d += tok
        ws_cost_micros_30d += cost
        dt = _ensure_utc(r.created_at)
        if dt is not None and dt >= cutoff_7d:
            ws_tokens_7d += tok
            ws_cost_micros_7d += cost

        u = user_by_id.get(r.user_id or "") or user_by_name.get(r.username or "")
        uid = u.id if u else ""
        if uid:
            user_tokens[uid] = user_tokens.get(uid, 0) + tok
            user_cost[uid] = user_cost.get(uid, 0) + cost
            user_reqs[uid] = user_reqs.get(uid, 0) + 1

        dept = _normalize_dept(u.department if u else "")
        dept_tokens[dept] = dept_tokens.get(dept, 0) + tok
        dept_cost[dept] = dept_cost.get(dept, 0) + cost
        dept_reqs[dept] = dept_reqs.get(dept, 0) + 1

        if r.api_key_id:
            key_tokens[r.api_key_id] = key_tokens.get(r.api_key_id, 0) + tok
            key_cost[r.api_key_id] = key_cost.get(r.api_key_id, 0) + cost
            key_reqs[r.api_key_id] = key_reqs.get(r.api_key_id, 0) + 1

    ws_cost_usd_30d = round(ws_cost_micros_30d / 1_000_000, 4)
    ws_token_limit = int(ws.monthly_token_quota or 68_000_000)
    ws_budget_limit = float(ws.monthly_budget_usd) if ws.monthly_budget_usd is not None else None
    ws_status = _quota_status(
        ws_tokens_30d, ws_token_limit, ws_cost_usd_30d, ws_budget_limit, ws_threshold
    )

    # Run-rate forecast based on last 7d (fallback to 30d if last 7d is empty)
    if ws_tokens_7d > 0 or ws_cost_micros_7d > 0:
        basis_days = 7
        avg_daily_tokens = ws_tokens_7d / 7
        avg_daily_cost = (ws_cost_micros_7d / 1_000_000) / 7
    else:
        basis_days = 30
        avg_daily_tokens = ws_tokens_30d / 30
        avg_daily_cost = ws_cost_usd_30d / 30

    days_to_token_exhaustion: int | None = None
    if ws_tokens_30d >= ws_token_limit:
        days_to_token_exhaustion = 0
    elif avg_daily_tokens > 0:
        days_to_token_exhaustion = math.ceil((ws_token_limit - ws_tokens_30d) / avg_daily_tokens)

    days_to_budget_exhaustion: int | None = None
    if ws_budget_limit is not None and ws_budget_limit > 0:
        if ws_cost_usd_30d >= ws_budget_limit:
            days_to_budget_exhaustion = 0
        elif avg_daily_cost > 0:
            days_to_budget_exhaustion = math.ceil(
                (ws_budget_limit - ws_cost_usd_30d) / avg_daily_cost
            )

    dept_member_count: dict[str, int] = {}
    for u in users:
        d = _normalize_dept(u.department)
        dept_member_count[d] = dept_member_count.get(d, 0) + 1

    all_depts = sorted(
        {_normalize_dept(u.department) for u in users} | set(policy_map.keys()) | {"默认部门"}
    )
    departments_out = []
    for dept in all_depts:
        pol = policy_map.get(dept)
        u_tok = dept_tokens.get(dept, 0)
        u_cost = round(dept_cost.get(dept, 0) / 1_000_000, 4)
        t_limit = (
            int(pol.monthly_token_quota) if (pol and pol.monthly_token_quota is not None) else None
        )
        b_limit = (
            float(pol.monthly_budget_usd) if (pol and pol.monthly_budget_usd is not None) else None
        )
        thresh = int(pol.alert_threshold or 80) if pol else ws_threshold
        st = _quota_status(u_tok, t_limit, u_cost, b_limit, thresh)
        departments_out.append(
            {
                "id": pol.id if pol else None,
                "department": dept,
                "member_count": dept_member_count.get(dept, 0),
                "requests_30d": dept_reqs.get(dept, 0),
                "used_tokens_30d": u_tok,
                "used_cost_usd_30d": u_cost,
                "monthly_token_quota": t_limit,
                "monthly_budget_usd": b_limit,
                "quota_enforce": bool(pol.quota_enforce) if pol else False,
                "alert_threshold": thresh,
                "note": pol.note if pol else "",
                "updated_by": pol.updated_by if pol else "",
                "updated_at": pol.updated_at.isoformat() if (pol and pol.updated_at) else "",
                "token_percent": _pct(u_tok, t_limit),
                "budget_percent": _pct(u_cost, b_limit),
                "token_ratio": _raw_ratio(u_tok, t_limit),
                "budget_ratio": _raw_ratio(u_cost, b_limit),
                "status": st,
                "has_policy": pol is not None,
            }
        )

    members_out = []
    for u in users:
        u_tok = user_tokens.get(u.id, 0)
        u_cost = round(user_cost.get(u.id, 0) / 1_000_000, 4)
        t_limit = int(u.monthly_token_quota) if u.monthly_token_quota is not None else None
        st = _quota_status(u_tok, t_limit, alert_threshold=ws_threshold)
        members_out.append(
            {
                "id": u.id,
                "username": u.username,
                "display_name": u.display_name or u.username,
                "department": _normalize_dept(u.department),
                "role": u.role,
                "is_active": bool(u.is_active),
                "requests_30d": user_reqs.get(u.id, 0),
                "used_tokens_30d": u_tok,
                "used_cost_usd_30d": u_cost,
                "monthly_token_quota": t_limit,
                "quota_enforce": bool(u.quota_enforce),
                "percent": _pct(u_tok, t_limit),
                "status": st,
            }
        )
    members_out.sort(key=lambda x: x["used_tokens_30d"], reverse=True)

    api_keys_out = []
    for k in api_keys:
        k_tok = key_tokens.get(k.id, 0)
        k_cost = round(key_cost.get(k.id, 0) / 1_000_000, 4)
        k_limit = int(k.monthly_token_quota) if k.monthly_token_quota is not None else None
        st = _quota_status(k_tok, k_limit, alert_threshold=ws_threshold)
        api_keys_out.append(
            {
                "id": k.id,
                "name": k.name,
                "key_prefix": k.key_prefix,
                "owner_type": k.owner_type,
                "status": k.status,
                "rate_limit_rpm": int(k.rate_limit_rpm or 0),
                "requests_30d": key_reqs.get(k.id, 0),
                "used_tokens_30d": k_tok,
                "used_cost_usd_30d": k_cost,
                "monthly_token_quota": k_limit,
                "percent": _pct(k_tok, k_limit),
                "quota_status": st,
            }
        )
    api_keys_out.sort(key=lambda x: x["used_tokens_30d"], reverse=True)

    warning_count = (
        (1 if ws_status == "warning" else 0)
        + sum(1 for d in departments_out if d["status"] == "warning")
        + sum(1 for m in members_out if m["status"] == "warning")
        + sum(1 for k in api_keys_out if k["quota_status"] == "warning")
    )
    exceeded_count = (
        (1 if ws_status == "exceeded" else 0)
        + sum(1 for d in departments_out if d["status"] == "exceeded")
        + sum(1 for m in members_out if m["status"] == "exceeded")
        + sum(1 for k in api_keys_out if k["quota_status"] == "exceeded")
    )
    enforced_count = (
        (1 if ws.quota_enforce else 0)
        + sum(1 for d in departments_out if d["quota_enforce"])
        + sum(1 for m in members_out if m["quota_enforce"])
        + sum(1 for k in api_keys_out if k["monthly_token_quota"] is not None)
    )

    return {
        "workspace": {
            "id": ws.id,
            "name": ws.name,
            "slug": ws.slug,
            "used_tokens_30d": ws_tokens_30d,
            "monthly_token_quota": ws_token_limit,
            "token_percent": _pct(ws_tokens_30d, ws_token_limit) or 0,
            "used_cost_usd_30d": ws_cost_usd_30d,
            "monthly_budget_usd": ws_budget_limit,
            "budget_percent": _pct(ws_cost_usd_30d, ws_budget_limit),
            "quota_enforce": bool(ws.quota_enforce),
            "alert_threshold": ws_threshold,
            "status": ws_status,
        },
        "forecast": {
            "basis_days": basis_days,
            "avg_daily_tokens": round(avg_daily_tokens),
            "avg_daily_cost_usd": round(avg_daily_cost, 4),
            "projected_30d_tokens": round(avg_daily_tokens * 30),
            "projected_30d_cost_usd": round(avg_daily_cost * 30, 4),
            "days_to_token_exhaustion": days_to_token_exhaustion,
            "days_to_budget_exhaustion": days_to_budget_exhaustion,
        },
        "summary": {
            "warning_count": warning_count,
            "exceeded_count": exceeded_count,
            "enforced_count": enforced_count,
            "configured_departments": sum(1 for d in departments_out if d["has_policy"]),
            "configured_members": sum(1 for m in members_out if m["monthly_token_quota"] is not None),
            "configured_api_keys": sum(
                1 for k in api_keys_out if k["monthly_token_quota"] is not None
            ),
        },
        "departments": departments_out,
        "members": members_out,
        "api_keys": api_keys_out,
    }


# ── Report Export ─────────────────────────────────────────────────────────


async def export_usage_report(
    db: AsyncSession,
    *,
    scope: str = "summary",
    fmt: str = "csv",
    days: int = 14,
    start_date: str = "",
    end_date: str = "",
    model: str = "",
    mode: str = "",
    source: str = "",
    department: str = "",
    username: str = "",
) -> tuple[bytes, str, str]:
    valid_scopes = {"summary", "daily", "models", "departments", "members", "api_keys"}
    target_scope = scope if scope in valid_scopes else "summary"
    data = await get_usage_analytics(
        db,
        days=days,
        start_date=start_date,
        end_date=end_date,
        model=model,
        mode=mode,
        source=source,
        department=department,
        username=username,
    )
    stamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
    if (fmt or "csv").lower() == "json":
        payload: Any = data if target_scope == "summary" else data.get(
            {
                "daily": "daily",
                "models": "by_model",
                "departments": "by_department",
                "members": "by_user",
                "api_keys": "by_api_key",
            }[target_scope],
            [],
        )
        return (
            json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"),
            "application/json; charset=utf-8",
            f"usage_{target_scope}_{stamp}.json",
        )

    buf = io.StringIO()
    writer = csv.writer(buf)

    if target_scope == "daily":
        writer.writerow(
            [
                "date",
                "requests",
                "ok_requests",
                "error_requests",
                "error_rate_pct",
                "input_tokens",
                "output_tokens",
                "total_tokens",
                "cost_usd",
                "ttft_ms",
                "p95_ms",
            ]
        )
        for row in data["daily"]:
            writer.writerow(
                [
                    row["full_date"],
                    row["requests"],
                    row["ok_requests"],
                    row["error_requests"],
                    row["error_rate"],
                    row["input_tokens"],
                    row["output_tokens"],
                    row["total_tokens"],
                    row["cost_usd"],
                    row["ttft_ms"],
                    row["p95_ms"],
                ]
            )
    elif target_scope == "models":
        writer.writerow(
            [
                "model",
                "pricing_source",
                "input_price_per_m",
                "output_price_per_m",
                "requests",
                "error_count",
                "error_rate_pct",
                "input_tokens",
                "output_tokens",
                "total_tokens",
                "share_pct",
                "avg_ttft_ms",
                "p95_ms",
                "cost_usd",
            ]
        )
        for row in data["by_model"]:
            writer.writerow(
                [
                    row["name"],
                    row["pricing_source"],
                    row["input_price_per_m"],
                    row["output_price_per_m"],
                    row["requests"],
                    row["error_count"],
                    row["error_rate"],
                    row["input_tokens"],
                    row["output_tokens"],
                    row["tokens"],
                    row["share_pct"],
                    row["avg_ttft_ms"],
                    row["p95_ms"],
                    row["cost_usd"],
                ]
            )
    elif target_scope == "departments":
        writer.writerow(
            [
                "department",
                "member_count",
                "active_members",
                "requests",
                "tokens",
                "avg_tokens_per_member",
                "cost_usd",
                "share_pct",
                "monthly_token_quota",
                "monthly_budget_usd",
                "quota_enforce",
                "quota_status",
            ]
        )
        for row in data["by_department"]:
            writer.writerow(
                [
                    row["department"],
                    row["member_count"],
                    row["active_members"],
                    row["requests"],
                    row["tokens"],
                    row["avg_tokens_per_member"],
                    row["cost_usd"],
                    row["share_pct"],
                    row["monthly_token_quota"] or "",
                    row["monthly_budget_usd"] or "",
                    row["quota_enforce"],
                    row["quota_status"],
                ]
            )
    elif target_scope == "members":
        writer.writerow(
            [
                "username",
                "display_name",
                "department",
                "role",
                "requests",
                "input_tokens",
                "output_tokens",
                "total_tokens",
                "avg_latency_ms",
                "cost_usd",
                "tokens_30d",
                "monthly_token_quota",
                "quota_enforce",
                "quota_status",
            ]
        )
        for row in data["by_user"]:
            writer.writerow(
                [
                    row["username"],
                    row["display_name"],
                    row["department"],
                    row["role"],
                    row["requests"],
                    row["input_tokens"],
                    row["output_tokens"],
                    row["total_tokens"],
                    row["avg_latency_ms"],
                    row["cost_usd"],
                    row["tokens_30d"],
                    row["monthly_token_quota"] or "",
                    row["quota_enforce"],
                    row["quota_status"],
                ]
            )
    elif target_scope == "api_keys":
        writer.writerow(
            [
                "api_key_id",
                "name",
                "key_prefix",
                "owner_type",
                "status",
                "requests",
                "tokens",
                "cost_usd",
                "tokens_30d",
                "monthly_token_quota",
                "quota_status",
            ]
        )
        for row in data["by_api_key"]:
            writer.writerow(
                [
                    row["api_key_id"],
                    row["name"],
                    row["key_prefix"],
                    row["owner_type"],
                    row["status"],
                    row["requests"],
                    row["tokens"],
                    row["cost_usd"],
                    row["tokens_30d"],
                    row["monthly_token_quota"] or "",
                    row["quota_status"],
                ]
            )
    else:
        writer.writerow(["metric", "value"])
        writer.writerow(["start_date", data["start_date"]])
        writer.writerow(["end_date", data["end_date"]])
        writer.writerow(["days", data["days"]])
        writer.writerow(["total_tokens", data["total_tokens"]])
        writer.writerow(["total_input_tokens", data["total_input_tokens"]])
        writer.writerow(["total_output_tokens", data["total_output_tokens"]])
        writer.writerow(["total_requests", data["total_requests"]])
        writer.writerow(["ok_requests", data["ok_requests"]])
        writer.writerow(["error_requests", data["error_requests"]])
        writer.writerow(["success_rate_pct", data["success_rate"]])
        writer.writerow(["avg_ttft_ms", data["avg_ttft_ms"]])
        writer.writerow(["p95_latency_ms", data["p95_latency_ms"]])
        writer.writerow(["total_cost_usd", data["total_cost_usd"]])
        writer.writerow(["avg_cost_per_request_usd", data["avg_cost_per_request_usd"]])

    return (
        buf.getvalue().encode("utf-8-sig"),
        "text/csv; charset=utf-8",
        f"usage_{target_scope}_{stamp}.csv",
    )
