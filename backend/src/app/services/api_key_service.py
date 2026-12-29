"""API Key lifecycle, governance, quota enforcement, telemetry, and diagnostics service."""

from __future__ import annotations

import hmac
import math
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.api_scopes import (
    API_KEY_PRESETS,
    API_SCOPE_REGISTRY,
    EXPIRING_SOON_DAYS,
    PERSONAL_ALLOWED_SCOPES,
    PERSONAL_MAX_ACTIVE_KEYS,
    PERSONAL_MAX_RPM,
    validate_ip_rules,
    validate_scopes,
)
from app.core.exceptions import (
    BadRequestError,
    ForbiddenError,
    NotFoundError,
    TooManyRequestsError,
)
from app.core.redis import API_KEY_RATELIMIT_PREFIX, redis_manager
from app.core.security import generate_api_key, hash_api_key
from app.models.audit import AuditLog, LlmUsageLog
from app.models.knowledge import KnowledgeBase
from app.models.platform import ApiKey
from app.models.user import User


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(dt: datetime | None) -> str:
    return dt.isoformat() if dt else ""


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _clean_str_list(values: list[str] | None, *, max_len: int = 120) -> list[str]:
    if not values:
        return []
    out: list[str] = []
    seen: set[str] = set()
    for raw in values:
        item = str(raw or "").strip()[:max_len]
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


def compute_effective_status(k: ApiKey, now: datetime | None = None) -> tuple[str, int | None]:
    """Return (effective_status, days_until_expiry)."""
    ref = now or _now()
    exp = _ensure_utc(k.expires_at)
    days_left: int | None = None
    if exp is not None:
        delta_seconds = (exp - ref).total_seconds()
        days_left = math.ceil(delta_seconds / 86400) if delta_seconds > 0 else 0

    if k.status == "revoked":
        return "revoked", days_left
    if k.status == "disabled":
        return "disabled", days_left
    if exp is not None and exp <= ref:
        return "expired", 0
    if exp is not None and exp <= ref + timedelta(days=EXPIRING_SOON_DAYS):
        return "expiring_soon", days_left
    return "active", days_left


def parse_expires_at(
    expires_at_str: str | None = None,
    expires_in_days: int | None = None,
) -> datetime | None:
    now = _now()
    if expires_in_days is not None:
        days = int(expires_in_days)
        if days < 1 or days > 3650:
            raise BadRequestError("有效天数须在 1-3650 之间", code="API_KEY_INVALID_EXPIRY")
        return now + timedelta(days=days)
    raw = (expires_at_str or "").strip()
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise BadRequestError("过期时间格式无效（需 ISO 8601）", code="API_KEY_INVALID_EXPIRY") from exc
    exp = _ensure_utc(parsed)
    if exp is None or exp <= now:
        raise BadRequestError("过期时间必须晚于当前时间", code="API_KEY_INVALID_EXPIRY")
    return exp


def _serialize_api_key(
    k: ApiKey,
    *,
    now: datetime | None = None,
    metrics: dict[str, int] | None = None,
    rotated_from_prefix: str | None = None,
) -> dict[str, Any]:
    eff_status, days_left = compute_effective_status(k, now=now)
    m = metrics or {}
    tokens_30d = int(m.get("tokens_30d", 0))
    quota = int(k.monthly_token_quota) if k.monthly_token_quota is not None else None
    quota_pct = round(min(100.0, (tokens_30d / quota) * 100), 1) if quota and quota > 0 else None
    return {
        "id": k.id,
        "user_id": k.user_id,
        "name": k.name,
        "description": k.description or "",
        "owner_type": k.owner_type or "workspace",
        "key_prefix": k.key_prefix,
        "scopes": k.scopes if isinstance(k.scopes, list) else [],
        "rate_limit_rpm": int(k.rate_limit_rpm or 120),
        "monthly_token_quota": quota,
        "allowed_ips": k.allowed_ips if isinstance(k.allowed_ips, list) else [],
        "allowed_kb_ids": k.allowed_kb_ids if isinstance(k.allowed_kb_ids, list) else [],
        "allowed_models": k.allowed_models if isinstance(k.allowed_models, list) else [],
        "status": k.status,
        "effective_status": eff_status,
        "days_until_expiry": days_left,
        "created_by": k.created_by_name,
        "expires_at": _iso(k.expires_at) or None,
        "last_used_at": _iso(k.last_used_at) or None,
        "last_used_ip": k.last_used_ip or "",
        "request_count": int(k.request_count or 0),
        "rotated_from_id": k.rotated_from_id,
        "rotated_from_prefix": rotated_from_prefix,
        "revoked_at": _iso(k.revoked_at) or None,
        "created_at": _iso(k.created_at),
        "updated_at": _iso(k.updated_at or k.created_at),
        "requests_7d": int(m.get("requests_7d", 0)),
        "tokens_7d": int(m.get("tokens_7d", 0)),
        "errors_7d": int(m.get("errors_7d", 0)),
        "tokens_30d": tokens_30d,
        "quota_percent": quota_pct,
    }


def get_scopes_metadata() -> dict[str, Any]:
    return {
        "scopes": API_SCOPE_REGISTRY,
        "presets": API_KEY_PRESETS,
        "personal_allowed_scopes": sorted(PERSONAL_ALLOWED_SCOPES),
        "personal_max_active_keys": PERSONAL_MAX_ACTIVE_KEYS,
        "personal_max_rpm": PERSONAL_MAX_RPM,
        "expiring_soon_days": EXPIRING_SOON_DAYS,
    }


async def _load_usage_metrics_map(
    db: AsyncSession, key_ids: list[str], *, now: datetime | None = None
) -> dict[str, dict[str, int]]:
    if not key_ids:
        return {}
    ref = now or _now()
    since_7d = ref - timedelta(days=7)
    since_30d = ref - timedelta(days=30)

    metrics: dict[str, dict[str, int]] = {
        kid: {"requests_7d": 0, "tokens_7d": 0, "errors_7d": 0, "tokens_30d": 0}
        for kid in key_ids
    }

    rows_30d = (
        await db.execute(
            select(
                LlmUsageLog.api_key_id,
                func.coalesce(func.sum(LlmUsageLog.total_tokens), 0),
            )
            .where(LlmUsageLog.api_key_id.in_(key_ids), LlmUsageLog.created_at >= since_30d)
            .group_by(LlmUsageLog.api_key_id)
        )
    ).all()
    for kid, tok_sum in rows_30d:
        if kid in metrics:
            metrics[kid]["tokens_30d"] = int(tok_sum or 0)

    rows_7d = (
        await db.execute(
            select(LlmUsageLog.api_key_id, LlmUsageLog.status, LlmUsageLog.total_tokens).where(
                LlmUsageLog.api_key_id.in_(key_ids), LlmUsageLog.created_at >= since_7d
            )
        )
    ).all()
    for kid, st, tok in rows_7d:
        if kid not in metrics:
            continue
        metrics[kid]["requests_7d"] += 1
        metrics[kid]["tokens_7d"] += int(tok or 0)
        if st != "ok":
            metrics[kid]["errors_7d"] += 1
    return metrics


async def get_api_key_tokens_30d(db: AsyncSession, api_key_id: str) -> int:
    since_30d = _now() - timedelta(days=30)
    total = (
        await db.execute(
            select(func.coalesce(func.sum(LlmUsageLog.total_tokens), 0)).where(
                LlmUsageLog.api_key_id == api_key_id,
                LlmUsageLog.created_at >= since_30d,
            )
        )
    ).scalar()
    return int(total or 0)


async def check_api_key_token_quota(db: AsyncSession, api_key_id: str | None) -> None:
    if not api_key_id:
        return
    row = (
        await db.execute(
            select(ApiKey.monthly_token_quota, ApiKey.name).where(ApiKey.id == api_key_id)
        )
    ).one_or_none()
    if not row or row[0] is None:
        return
    quota = int(row[0])
    if quota <= 0:
        return
    used = await get_api_key_tokens_30d(db, api_key_id)
    if used >= quota:
        raise TooManyRequestsError(
            f"API 密钥「{row[1]}」近 30 日 Token 用量（{used:,}）已达配额上限（{quota:,}）",
            code="API_KEY_QUOTA_EXCEEDED",
        )


def ensure_api_key_model_allowed(user: dict[str, Any], *candidate_models: str) -> None:
    allowlist = user.get("api_key_allowed_models")
    if not isinstance(allowlist, list) or not allowlist:
        return
    allowed_set = {str(m).strip() for m in allowlist if str(m).strip()}
    if not allowed_set:
        return
    candidates = [str(m).strip() for m in candidate_models if str(m).strip()]
    if not candidates:
        return
    if any(c in allowed_set for c in candidates):
        return
    raise ForbiddenError(
        f"当前 API 密钥无权调用模型 {', '.join(candidates)}（允许范围: {', '.join(sorted(allowed_set))}）",
        code="API_KEY_MODEL_DENIED",
    )


async def _fetch_key_or_404(
    db: AsyncSession,
    key_id: str,
    *,
    only_user_id: str | None = None,
    only_personal: bool = False,
) -> ApiKey:
    stmt = select(ApiKey).where(ApiKey.id == key_id)
    if only_user_id is not None:
        stmt = stmt.where(ApiKey.user_id == only_user_id)
    if only_personal:
        stmt = stmt.where(ApiKey.owner_type == "personal")
    k = (await db.execute(stmt)).scalar_one_or_none()
    if not k:
        raise NotFoundError("API 密钥不存在", code="API_KEY_NOT_FOUND")
    return k


async def _resolve_rotated_prefixes(db: AsyncSession, keys: list[ApiKey]) -> dict[str, str]:
    parent_ids = list({k.rotated_from_id for k in keys if k.rotated_from_id})
    if not parent_ids:
        return {}
    rows = (
        await db.execute(select(ApiKey.id, ApiKey.key_prefix).where(ApiKey.id.in_(parent_ids)))
    ).all()
    return {str(r[0]): str(r[1]) for r in rows}


async def list_api_keys(
    db: AsyncSession,
    *,
    q: str = "",
    status: str = "",
    owner_type: str = "",
    scope: str = "",
    page: int = 1,
    page_size: int = 20,
    only_user_id: str | None = None,
    only_personal: bool = False,
) -> dict[str, Any]:
    stmt = select(ApiKey).order_by(desc(ApiKey.created_at))
    if only_user_id is not None:
        stmt = stmt.where(ApiKey.user_id == only_user_id)
    if only_personal:
        stmt = stmt.where(ApiKey.owner_type == "personal")
    all_rows = (await db.execute(stmt)).scalars().all()

    now = _now()
    metrics_map = await _load_usage_metrics_map(db, [k.id for k in all_rows], now=now)
    prefix_map = await _resolve_rotated_prefixes(db, list(all_rows))

    stats = {
        "total": len(all_rows),
        "active": 0,
        "expiring_soon": 0,
        "expired": 0,
        "disabled": 0,
        "revoked": 0,
        "workspace_count": 0,
        "personal_count": 0,
        "requests_7d": 0,
        "tokens_7d": 0,
    }
    serialized_all: list[dict[str, Any]] = []
    for k in all_rows:
        m = metrics_map.get(k.id, {})
        item = _serialize_api_key(
            k,
            now=now,
            metrics=m,
            rotated_from_prefix=prefix_map.get(k.rotated_from_id or ""),
        )
        serialized_all.append(item)
        eff = item["effective_status"]
        if eff in ("active", "expiring_soon"):
            stats["active"] += 1
        if eff == "expiring_soon":
            stats["expiring_soon"] += 1
        elif eff == "expired":
            stats["expired"] += 1
        elif eff == "disabled":
            stats["disabled"] += 1
        elif eff == "revoked":
            stats["revoked"] += 1
        if item["owner_type"] == "personal":
            stats["personal_count"] += 1
        else:
            stats["workspace_count"] += 1
        stats["requests_7d"] += int(m.get("requests_7d", 0))
        stats["tokens_7d"] += int(m.get("tokens_7d", 0))

    q_norm = (q or "").strip().lower()
    st_norm = (status or "").strip().lower()
    ot_norm = (owner_type or "").strip().lower()
    sc_norm = (scope or "").strip()

    filtered: list[dict[str, Any]] = []
    for item in serialized_all:
        if ot_norm and ot_norm != "all" and item["owner_type"] != ot_norm:
            continue
        if sc_norm and sc_norm != "all" and sc_norm not in item["scopes"]:
            continue
        if st_norm and st_norm != "all":
            eff = item["effective_status"]
            if st_norm == "active_group" or st_norm == "active":
                if eff not in ("active", "expiring_soon"):
                    continue
            elif st_norm == "expiring_or_expired":
                if eff not in ("expiring_soon", "expired"):
                    continue
            elif st_norm == "inactive":
                if eff not in ("disabled", "revoked"):
                    continue
            elif eff != st_norm:
                continue
        if q_norm:
            hay = f"{item['name']} {item['description']} {item['key_prefix']} {item['created_by']}".lower()
            if q_norm not in hay:
                continue
        filtered.append(item)

    total = len(filtered)
    safe_page = max(1, int(page))
    safe_size = max(1, min(100, int(page_size)))
    start = (safe_page - 1) * safe_size
    page_items = filtered[start : start + safe_size]

    return {
        "items": page_items,
        "total": total,
        "page": safe_page,
        "page_size": safe_size,
        "stats": stats,
    }


async def get_api_key_detail(
    db: AsyncSession,
    key_id: str,
    *,
    days: int = 14,
    only_user_id: str | None = None,
    only_personal: bool = False,
) -> dict[str, Any]:
    k = await _fetch_key_or_404(
        db, key_id, only_user_id=only_user_id, only_personal=only_personal
    )
    now = _now()
    span_days = max(1, min(90, int(days)))
    start_day = (now - timedelta(days=span_days - 1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )

    metrics_map = await _load_usage_metrics_map(db, [k.id], now=now)
    prefix_map = await _resolve_rotated_prefixes(db, [k])
    item = _serialize_api_key(
        k,
        now=now,
        metrics=metrics_map.get(k.id),
        rotated_from_prefix=prefix_map.get(k.rotated_from_id or ""),
    )

    # Resolve KB names for display
    kb_ids = item["allowed_kb_ids"]
    kb_names: list[dict[str, str]] = []
    if kb_ids:
        kb_rows = (
            await db.execute(
                select(KnowledgeBase.id, KnowledgeBase.name).where(KnowledgeBase.id.in_(kb_ids))
            )
        ).all()
        name_map = {str(r[0]): str(r[1]) for r in kb_rows}
        kb_names = [{"id": kid, "name": name_map.get(kid, kid)} for kid in kb_ids]
    item["allowed_kb_names"] = kb_names

    # Daily trend from LlmUsageLog
    usage_rows = (
        await db.execute(
            select(LlmUsageLog)
            .where(LlmUsageLog.api_key_id == k.id, LlmUsageLog.created_at >= start_day)
            .order_by(desc(LlmUsageLog.created_at))
        )
    ).scalars().all()

    daily_map: dict[str, dict[str, Any]] = {}
    for i in range(span_days):
        d = (start_day + timedelta(days=i)).strftime("%Y-%m-%d")
        daily_map[d] = {
            "date": d[5:],
            "full_date": d,
            "requests": 0,
            "tokens": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "errors": 0,
        }

    total_req = 0
    total_tok = 0
    total_in = 0
    total_out = 0
    total_err = 0
    total_cost_micros = 0
    latency_sum = 0
    for r in usage_rows:
        dt = _ensure_utc(r.created_at)
        total_req += 1
        total_tok += int(r.total_tokens or 0)
        total_in += int(r.prompt_tokens or 0)
        total_out += int(r.completion_tokens or 0)
        total_cost_micros += int(r.cost_usd_micros or 0)
        latency_sum += int(r.latency_ms or 0)
        if r.status != "ok":
            total_err += 1
        if dt is not None:
            dk = dt.strftime("%Y-%m-%d")
            if dk in daily_map:
                b = daily_map[dk]
                b["requests"] += 1
                b["tokens"] += int(r.total_tokens or 0)
                b["input_tokens"] += int(r.prompt_tokens or 0)
                b["output_tokens"] += int(r.completion_tokens or 0)
                if r.status != "ok":
                    b["errors"] += 1

    # Recent 15 traces
    recent_trace_rows = (
        await db.execute(
            select(LlmUsageLog)
            .where(LlmUsageLog.api_key_id == k.id)
            .order_by(desc(LlmUsageLog.created_at))
            .limit(15)
        )
    ).scalars().all()
    recent_traces = [
        {
            "id": f"tr-{r.id}",
            "timestamp": _iso(r.created_at),
            "mode": r.mode,
            "model": r.model,
            "status": r.status,
            "total_tokens": int(r.total_tokens or 0),
            "latency_ms": int(r.latency_ms or 0),
            "query_preview": r.query_preview or "",
            "error_message": r.error_message or "",
        }
        for r in recent_trace_rows
    ]

    # Recent 20 audit events for this key
    audit_rows = (
        await db.execute(
            select(AuditLog)
            .where(AuditLog.resource_type == "api_key", AuditLog.resource_id == k.id)
            .order_by(desc(AuditLog.created_at))
            .limit(20)
        )
    ).scalars().all()
    audit_logs = [
        {
            "id": a.id,
            "username": a.username,
            "action": a.action,
            "detail": a.detail if isinstance(a.detail, dict) else {},
            "ip_address": a.ip_address or "",
            "created_at": _iso(a.created_at),
        }
        for a in audit_rows
    ]

    return {
        "key": item,
        "usage_summary": {
            "days": span_days,
            "requests": total_req,
            "tokens": total_tok,
            "input_tokens": total_in,
            "output_tokens": total_out,
            "errors": total_err,
            "error_rate": round((total_err / total_req) * 100, 1) if total_req else 0.0,
            "avg_latency_ms": round(latency_sum / total_req) if total_req else 0,
            "cost_usd": round(total_cost_micros / 1_000_000, 4),
        },
        "daily": list(daily_map.values()),
        "recent_traces": recent_traces,
        "audit_logs": audit_logs,
    }


async def _enforce_personal_active_limit(db: AsyncSession, user_id: str) -> None:
    now = _now()
    rows = (
        await db.execute(
            select(ApiKey).where(
                ApiKey.user_id == user_id,
                ApiKey.owner_type == "personal",
                ApiKey.status == "active",
            )
        )
    ).scalars().all()
    active_count = 0
    for r in rows:
        eff, _ = compute_effective_status(r, now=now)
        if eff in ("active", "expiring_soon"):
            active_count += 1
    if active_count >= PERSONAL_MAX_ACTIVE_KEYS:
        raise BadRequestError(
            f"每位成员最多同时拥有 {PERSONAL_MAX_ACTIVE_KEYS} 个生效中的个人 API 密钥，请先吊销旧密钥",
            code="API_KEY_PERSONAL_LIMIT",
        )


async def create_api_key(
    db: AsyncSession,
    *,
    user: dict[str, Any],
    name: str,
    scopes: list[str],
    rate_limit_rpm: int | None = None,
    expires_at_str: str | None = None,
    expires_in_days: int | None = None,
    description: str = "",
    owner_type: str = "workspace",
    monthly_token_quota: int | None = None,
    allowed_ips: list[str] | None = None,
    allowed_kb_ids: list[str] | None = None,
    allowed_models: list[str] | None = None,
    personal_mode: bool = False,
) -> dict[str, Any]:
    effective_owner_type = "personal" if personal_mode else (
        "personal" if owner_type == "personal" else "workspace"
    )
    clean_scopes = validate_scopes(scopes, personal_only=personal_mode)
    effective_rpm = (
        int(rate_limit_rpm)
        if rate_limit_rpm is not None
        else (PERSONAL_MAX_RPM if personal_mode else 120)
    )
    if personal_mode:
        if effective_rpm > PERSONAL_MAX_RPM:
            raise BadRequestError(
                f"个人 API 密钥速率上限不能超过 {PERSONAL_MAX_RPM} RPM",
                code="API_KEY_RPM_LIMIT",
            )
        await _enforce_personal_active_limit(db, user["user_id"])

    clean_ips = validate_ip_rules(allowed_ips)
    clean_kbs = _clean_str_list(allowed_kb_ids, max_len=64)
    clean_models = _clean_str_list(allowed_models, max_len=120)
    expires_at = parse_expires_at(expires_at_str=expires_at_str, expires_in_days=expires_in_days)

    raw_secret, prefix, key_hash = generate_api_key()
    entry = ApiKey(
        id=str(uuid.uuid4()),
        user_id=user["user_id"],
        created_by_name=user.get("display_name") or user.get("username") or "",
        name=name.strip()[:120],
        description=(description or "").strip()[:500],
        owner_type=effective_owner_type,
        key_prefix=prefix,
        key_hash=key_hash,
        scopes=clean_scopes,
        rate_limit_rpm=max(1, min(PERSONAL_MAX_RPM if personal_mode else 6000, effective_rpm)),
        monthly_token_quota=int(monthly_token_quota) if monthly_token_quota is not None else None,
        allowed_ips=clean_ips,
        allowed_kb_ids=clean_kbs,
        allowed_models=clean_models,
        status="active",
        expires_at=expires_at,
        request_count=0,
        last_used_ip="",
    )
    db.add(entry)
    await db.commit()
    await db.refresh(entry)
    payload = _serialize_api_key(entry)
    payload["raw_key"] = raw_secret
    return payload


async def update_api_key(
    db: AsyncSession,
    key_id: str,
    updates: dict[str, Any],
    *,
    only_user_id: str | None = None,
    personal_mode: bool = False,
) -> dict[str, Any]:
    k = await _fetch_key_or_404(
        db, key_id, only_user_id=only_user_id, only_personal=personal_mode
    )
    if k.status == "revoked":
        raise BadRequestError("已吊销的密钥不支持编辑", code="API_KEY_REVOKED")

    if updates.get("name") is not None:
        cleaned = str(updates["name"]).strip()[:120]
        if not cleaned:
            raise BadRequestError("密钥名称不能为空")
        k.name = cleaned
    if updates.get("description") is not None:
        k.description = str(updates["description"]).strip()[:500]
    if updates.get("scopes") is not None:
        k.scopes = validate_scopes(
            list(updates["scopes"]), personal_only=personal_mode or k.owner_type == "personal"
        )
    if updates.get("rate_limit_rpm") is not None:
        rpm = int(updates["rate_limit_rpm"])
        if personal_mode and rpm > PERSONAL_MAX_RPM:
            raise BadRequestError(
                f"个人 API 密钥速率上限不能超过 {PERSONAL_MAX_RPM} RPM",
                code="API_KEY_RPM_LIMIT",
            )
        k.rate_limit_rpm = max(1, min(6000, rpm))

    if updates.get("clear_monthly_token_quota"):
        k.monthly_token_quota = None
    elif updates.get("monthly_token_quota") is not None:
        k.monthly_token_quota = int(updates["monthly_token_quota"])

    if updates.get("clear_expires_at"):
        k.expires_at = None
    elif updates.get("expires_in_days") is not None or updates.get("expires_at") is not None:
        k.expires_at = parse_expires_at(
            expires_at_str=updates.get("expires_at"),
            expires_in_days=updates.get("expires_in_days"),
        )

    if updates.get("allowed_ips") is not None:
        k.allowed_ips = validate_ip_rules(list(updates["allowed_ips"]))
    if updates.get("allowed_kb_ids") is not None:
        k.allowed_kb_ids = _clean_str_list(list(updates["allowed_kb_ids"]), max_len=64)
    if updates.get("allowed_models") is not None:
        k.allowed_models = _clean_str_list(list(updates["allowed_models"]), max_len=120)

    k.updated_at = _now()
    await db.commit()
    await db.refresh(k)
    metrics_map = await _load_usage_metrics_map(db, [k.id])
    return _serialize_api_key(k, metrics=metrics_map.get(k.id))


async def toggle_api_key(
    db: AsyncSession,
    key_id: str,
    *,
    enabled: bool,
    only_user_id: str | None = None,
    personal_mode: bool = False,
) -> dict[str, Any]:
    k = await _fetch_key_or_404(
        db, key_id, only_user_id=only_user_id, only_personal=personal_mode
    )
    if k.status == "revoked":
        raise BadRequestError("已吊销的密钥无法暂停或恢复", code="API_KEY_REVOKED")
    if personal_mode and enabled and k.status == "disabled":
        await _enforce_personal_active_limit(db, k.user_id)
    k.status = "active" if enabled else "disabled"
    k.updated_at = _now()
    await db.commit()
    await db.refresh(k)
    metrics_map = await _load_usage_metrics_map(db, [k.id])
    return _serialize_api_key(k, metrics=metrics_map.get(k.id))


async def rotate_api_key(
    db: AsyncSession,
    key_id: str,
    *,
    user: dict[str, Any],
    grace_period_hours: int = 0,
    new_name: str | None = None,
    only_user_id: str | None = None,
    personal_mode: bool = False,
) -> dict[str, Any]:
    old = await _fetch_key_or_404(
        db, key_id, only_user_id=only_user_id, only_personal=personal_mode
    )
    if old.status == "revoked":
        raise BadRequestError("已吊销的密钥不支持轮换，请直接创建新密钥", code="API_KEY_REVOKED")

    now = _now()
    raw_secret, prefix, key_hash = generate_api_key()
    old_exp = _ensure_utc(old.expires_at)
    new_exp = old_exp if (old_exp is not None and old_exp > now) else None
    safe_name = (new_name or old.name).strip()[:120] or old.name

    replacement = ApiKey(
        id=str(uuid.uuid4()),
        user_id=old.user_id,
        created_by_name=user.get("display_name") or user.get("username") or old.created_by_name,
        name=safe_name,
        description=old.description or "",
        owner_type=old.owner_type or ("personal" if personal_mode else "workspace"),
        key_prefix=prefix,
        key_hash=key_hash,
        scopes=list(old.scopes) if isinstance(old.scopes, list) else ["chat:stream"],
        rate_limit_rpm=int(old.rate_limit_rpm or 120),
        monthly_token_quota=old.monthly_token_quota,
        allowed_ips=list(old.allowed_ips) if isinstance(old.allowed_ips, list) else [],
        allowed_kb_ids=list(old.allowed_kb_ids) if isinstance(old.allowed_kb_ids, list) else [],
        allowed_models=list(old.allowed_models) if isinstance(old.allowed_models, list) else [],
        status="active",
        expires_at=new_exp,
        rotated_from_id=old.id,
        request_count=0,
        last_used_ip="",
    )
    db.add(replacement)

    grace_hours = max(0, min(720, int(grace_period_hours)))
    if grace_hours == 0:
        old.status = "revoked"
        old.revoked_at = now
    else:
        grace_deadline = now + timedelta(hours=grace_hours)
        old.expires_at = min(old_exp, grace_deadline) if old_exp is not None else grace_deadline
    old.updated_at = now

    await db.commit()
    await db.refresh(replacement)
    await db.refresh(old)

    new_payload = _serialize_api_key(replacement, now=now, rotated_from_prefix=old.key_prefix)
    new_payload["raw_key"] = raw_secret
    old_payload = _serialize_api_key(old, now=now)
    return {
        "new_key": new_payload,
        "old_key": old_payload,
        "grace_period_hours": grace_hours,
    }


async def revoke_api_key(
    db: AsyncSession,
    key_id: str,
    *,
    only_user_id: str | None = None,
    only_personal: bool = False,
) -> dict[str, Any]:
    k = await _fetch_key_or_404(
        db, key_id, only_user_id=only_user_id, only_personal=only_personal
    )
    now = _now()
    k.status = "revoked"
    k.revoked_at = now
    k.updated_at = now
    await db.commit()
    await db.refresh(k)
    return _serialize_api_key(k, now=now)


async def batch_revoke_api_keys(db: AsyncSession, ids: list[str]) -> dict[str, Any]:
    clean_ids = _clean_str_list(ids, max_len=64)
    if not clean_ids:
        return {"revoked_count": 0, "ids": []}
    rows = (await db.execute(select(ApiKey).where(ApiKey.id.in_(clean_ids)))).scalars().all()
    now = _now()
    revoked_ids: list[str] = []
    for k in rows:
        if k.status != "revoked":
            k.status = "revoked"
            k.revoked_at = now
            k.updated_at = now
            revoked_ids.append(k.id)
    await db.commit()
    return {"revoked_count": len(revoked_ids), "ids": revoked_ids}


async def delete_api_key(
    db: AsyncSession,
    key_id: str,
    *,
    only_user_id: str | None = None,
    only_personal: bool = False,
) -> dict[str, str]:
    k = await _fetch_key_or_404(
        db, key_id, only_user_id=only_user_id, only_personal=only_personal
    )
    info = {"id": k.id, "name": k.name, "key_prefix": k.key_prefix}
    await db.delete(k)
    await db.commit()
    return info


async def batch_delete_api_keys(db: AsyncSession, ids: list[str]) -> dict[str, Any]:
    clean_ids = _clean_str_list(ids, max_len=64)
    if not clean_ids:
        return {"deleted_count": 0, "ids": []}
    rows = (await db.execute(select(ApiKey).where(ApiKey.id.in_(clean_ids)))).scalars().all()
    deleted_ids = [k.id for k in rows]
    for k in rows:
        await db.delete(k)
    await db.commit()
    return {"deleted_count": len(deleted_ids), "ids": deleted_ids}


async def verify_api_key(
    db: AsyncSession,
    key_id: str,
    *,
    raw_key: str = "",
    only_user_id: str | None = None,
    only_personal: bool = False,
) -> dict[str, Any]:
    """Run non-destructive policy, quota, ACL, LLM readiness, and optional raw-key match checks."""
    from app.services import config_service, retrieval_service

    k = await _fetch_key_or_404(
        db, key_id, only_user_id=only_user_id, only_personal=only_personal
    )
    now = _now()
    eff_status, days_left = compute_effective_status(k, now=now)
    checks: list[dict[str, str]] = []

    # 1. Key status & expiry
    if eff_status == "active":
        checks.append(
            {"name": "密钥状态与有效期", "status": "ok", "message": "密钥处于生效状态，可正常鉴权"}
        )
    elif eff_status == "expiring_soon":
        checks.append(
            {
                "name": "密钥状态与有效期",
                "status": "warn",
                "message": f"密钥生效中，但将在 {days_left} 天内过期，建议提前平滑轮换",
            }
        )
    elif eff_status == "disabled":
        checks.append(
            {"name": "密钥状态与有效期", "status": "error", "message": "密钥当前已暂停使用"}
        )
    elif eff_status == "expired":
        checks.append(
            {"name": "密钥状态与有效期", "status": "error", "message": "密钥已超过有效期"}
        )
    else:
        checks.append(
            {"name": "密钥状态与有效期", "status": "error", "message": "密钥已被吊销，无法恢复"}
        )

    # 2. Owner account status
    owner = (await db.execute(select(User).where(User.id == k.user_id))).scalar_one_or_none()
    if owner and owner.is_active:
        checks.append(
            {
                "name": "签发者账号状态",
                "status": "ok",
                "message": f"签发者 {owner.display_name or owner.username} 账号正常",
            }
        )
    else:
        checks.append(
            {"name": "签发者账号状态", "status": "error", "message": "签发者账号不存在或已禁用"}
        )

    # 3. Rate limit bucket status
    rpm_limit = max(1, int(k.rate_limit_rpm or 120))
    rl_usage = await redis_manager.get_rate_limit_usage(
        f"{API_KEY_RATELIMIT_PREFIX}{k.id}", rpm_limit, window_seconds=60
    )
    checks.append(
        {
            "name": "分钟速率限流（RPM）",
            "status": "ok" if rl_usage["remaining"] > 0 else "warn",
            "message": f"当前分钟已使用 {rl_usage['used']} / {rl_usage['limit']} 次（剩余 {rl_usage['remaining']}）",
        }
    )

    # 4. 30d Token quota
    tokens_30d = await get_api_key_tokens_30d(db, k.id)
    quota = int(k.monthly_token_quota) if k.monthly_token_quota is not None else None
    quota_pct = round(min(100.0, (tokens_30d / quota) * 100), 1) if quota and quota > 0 else None
    if quota is None:
        checks.append(
            {
                "name": "30 日 Token 配额",
                "status": "ok",
                "message": f"未设置单 Key 上限（近 30 日已消耗 {tokens_30d:,} Tokens）",
            }
        )
    elif tokens_30d >= quota:
        checks.append(
            {
                "name": "30 日 Token 配额",
                "status": "error",
                "message": f"已达配额上限：{tokens_30d:,} / {quota:,} Tokens",
            }
        )
    elif quota_pct is not None and quota_pct >= 80:
        checks.append(
            {
                "name": "30 日 Token 配额",
                "status": "warn",
                "message": f"配额使用率较高：{tokens_30d:,} / {quota:,}（{quota_pct}%）",
            }
        )
    else:
        checks.append(
            {
                "name": "30 日 Token 配额",
                "status": "ok",
                "message": f"配额充足：{tokens_30d:,} / {quota:,} Tokens（{quota_pct or 0}%）",
            }
        )

    # 5. KB intersection
    effective_kb_count = 0
    if owner:
        pseudo_user = {
            "id": owner.id,
            "user_id": owner.id,
            "role": owner.role,
            "is_super_admin": owner.role == "super_admin",
            "permissions": owner.permissions if isinstance(owner.permissions, list) else [],
            "api_key_allowed_kb_ids": k.allowed_kb_ids if isinstance(k.allowed_kb_ids, list) else [],
        }
        effective_kbs = await retrieval_service.get_allowed_kb_ids(db, pseudo_user)
        effective_kb_count = len(effective_kbs)
    kb_rules = k.allowed_kb_ids if isinstance(k.allowed_kb_ids, list) else []
    checks.append(
        {
            "name": "知识库访问边界",
            "status": "ok" if (effective_kb_count > 0 or not kb_rules) else "warn",
            "message": (
                f"已限定 {len(kb_rules)} 个白名单知识库，与签发者交集后可访问 {effective_kb_count} 个"
                if kb_rules
                else f"未限定白名单，沿用签发者 ACL（当前可访问 {effective_kb_count} 个）"
            ),
        }
    )

    # 6. Model allowlist & LLM readiness
    cfg = await config_service.get_effective_config(db)
    has_live_llm = bool(str(cfg.get("llm_api_key") or "").strip()) or (
        str(cfg.get("llm_provider") or "").lower() == "ollama"
    )
    model_rules = k.allowed_models if isinstance(k.allowed_models, list) else []
    checks.append(
        {
            "name": "模型服务与白名单",
            "status": "ok" if has_live_llm else "warn",
            "message": (
                f"上游 LLM 已就绪（{'已限定模型: ' + ', '.join(model_rules) if model_rules else '不限模型'}）"
                if has_live_llm
                else "当前未配置外部 LLM 密钥，推理接口将走检索摘要离线回退模式"
            ),
        }
    )

    # 7. IP allowlist
    ip_rules = k.allowed_ips if isinstance(k.allowed_ips, list) else []
    checks.append(
        {
            "name": "IP / CIDR 访问控制",
            "status": "ok",
            "message": (
                f"已启用 {len(ip_rules)} 条白名单规则（{', '.join(ip_rules[:3])}）"
                if ip_rules
                else "未限制来源 IP（建议生产环境配置内网网段白名单）"
            ),
        }
    )

    # 8. Optional raw secret hash verification (never logged or persisted)
    cleaned_raw = (raw_key or "").strip()
    if cleaned_raw:
        digest = hash_api_key(cleaned_raw)
        if hmac.compare_digest(digest, k.key_hash):
            checks.append(
                {
                    "name": "密钥明文一致性校验",
                    "status": "ok",
                    "message": "输入的明文与服务端 SHA-256 摘要完全匹配",
                }
            )
        else:
            checks.append(
                {
                    "name": "密钥明文一致性校验",
                    "status": "error",
                    "message": "输入的明文与该密钥记录摘要不匹配",
                }
            )

    overall_ok = all(c["status"] != "error" for c in checks)
    return {
        "ok": overall_ok,
        "checked_at": _iso(now),
        "checks": checks,
        "rate_limit": rl_usage,
        "quota": {
            "tokens_30d": tokens_30d,
            "monthly_token_quota": quota,
            "percent": quota_pct,
        },
        "effective_kb_count": effective_kb_count,
    }
