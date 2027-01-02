"""Personal center aggregation, preferences normalization, security logs, and data export service."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import NotFoundError
from app.core.permissions import PERM_GROUPS
from app.core.redis import redis_manager
from app.core.security import verify_password
from app.models.audit import AuditLog, LlmUsageLog
from app.models.chat import Artifact, Conversation, ConversationFolder, MemoryFact
from app.models.platform import ApiKey, DepartmentQuota, PromptTemplate
from app.models.user import User, UserSession
from app.services import audit_service, auth_service, user_service, workspace_service

ALLOWED_THEME_MODES = {"system", "light", "dark"}
ALLOWED_CHAT_MODES = {"agent", "rag"}
ALLOWED_SEND_SHORTCUTS = {"enter", "ctrl_enter"}
ALLOWED_REPLY_STYLES = {"balanced", "concise", "detailed", "structured"}
ALLOWED_REPLY_LANGUAGES = {"auto", "zh-CN", "en"}

STYLE_PROMPT_MAP: dict[str, str] = {
    "concise": "回答风格偏好：简洁扼要，直奔结论，减少冗余铺垫与重复表述。",
    "detailed": "回答风格偏好：详尽深入，充分展开背景逻辑、关键步骤、边界条件与示例。",
    "structured": "回答风格偏好：结构化表达，优先使用标题、要点清单与对比表格组织内容。",
}

LANGUAGE_PROMPT_MAP: dict[str, str] = {
    "zh-CN": "语言偏好：默认使用简体中文回复（代码与专有名词保留原文）。",
    "en": "Language preference: Respond in English by default unless explicitly asked otherwise.",
}


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _quota_pct(used: int, limit: int | None) -> int | None:
    if limit is None or limit <= 0:
        return None
    return min(100, round((used / limit) * 100))


def _quota_status(used: int, limit: int | None, alert_threshold: int = 80) -> str:
    if limit is None or limit <= 0:
        return "unlimited"
    threshold = max(50, min(99, int(alert_threshold or 80)))
    if used >= limit:
        return "exceeded"
    if (used / limit) * 100 >= threshold:
        return "warning"
    return "normal"


def normalize_user_preferences(patch: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalize a partial user preferences update dictionary."""
    out: dict[str, Any] = {}
    if not isinstance(patch, dict):
        return out

    if "theme_mode" in patch:
        val = str(patch["theme_mode"] or "").strip()
        if val in ALLOWED_THEME_MODES:
            out["theme_mode"] = val
    if "default_chat_mode" in patch:
        val = str(patch["default_chat_mode"] or "").strip()
        if val in ALLOWED_CHAT_MODES:
            out["default_chat_mode"] = val
    if "send_shortcut" in patch:
        val = str(patch["send_shortcut"] or "").strip()
        if val in ALLOWED_SEND_SHORTCUTS:
            out["send_shortcut"] = val
    if "auto_create_canvas" in patch and isinstance(patch["auto_create_canvas"], bool):
        out["auto_create_canvas"] = patch["auto_create_canvas"]
    if "active_workspace_id" in patch:
        raw_ws = str(patch["active_workspace_id"] or "").strip()[:64]
        if raw_ws:
            out["active_workspace_id"] = raw_ws

    if "ai_reply_style" in patch:
        val = str(patch["ai_reply_style"] or "").strip()
        if val in ALLOWED_REPLY_STYLES:
            out["ai_reply_style"] = val
    if "ai_reply_language" in patch:
        val = str(patch["ai_reply_language"] or "").strip()
        if val in ALLOWED_REPLY_LANGUAGES:
            out["ai_reply_language"] = val
    if "ai_custom_instructions" in patch:
        out["ai_custom_instructions"] = str(patch["ai_custom_instructions"] or "").strip()[:1000]
    if "memory_auto_extract" in patch and isinstance(patch["memory_auto_extract"], bool):
        out["memory_auto_extract"] = patch["memory_auto_extract"]
    if "default_agent_id" in patch:
        raw_agent = patch["default_agent_id"]
        if raw_agent is None or str(raw_agent).strip() == "":
            out["default_agent_id"] = None
        else:
            out["default_agent_id"] = str(raw_agent).strip()[:64]
    if "default_model" in patch:
        raw_model = patch["default_model"]
        if raw_model is None or str(raw_model).strip() == "":
            out["default_model"] = None
        else:
            out["default_model"] = str(raw_model).strip()[:120]

    return out


def build_personalization_prompt(prefs: dict[str, Any] | None) -> str:
    """Assemble user personalization instructions to inject into the chat system prompt."""
    if not isinstance(prefs, dict):
        return ""
    lines: list[str] = []
    style = str(prefs.get("ai_reply_style") or "balanced").strip()
    if style in STYLE_PROMPT_MAP:
        lines.append(STYLE_PROMPT_MAP[style])
    lang = str(prefs.get("ai_reply_language") or "auto").strip()
    if lang in LANGUAGE_PROMPT_MAP:
        lines.append(LANGUAGE_PROMPT_MAP[lang])
    custom = str(prefs.get("ai_custom_instructions") or "").strip()[:1000]
    if custom:
        lines.append(f"用户自定义指令：\n{custom}")
    return "\n".join(lines)


async def get_profile_overview(db: AsyncSession, current_user: dict[str, Any]) -> dict[str, Any]:
    user_id = str(current_user["user_id"])
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not user:
        raise NotFoundError("用户不存在")

    now = datetime.now(UTC)
    cutoff_30d = now - timedelta(days=30)

    is_online = await redis_manager.is_user_online(user.id)
    tokens_30d = await user_service.get_user_tokens_30d(db, user.id)
    user_pub = auth_service.user_to_public(user, is_online=is_online, tokens_30d=tokens_30d)

    # Sessions summary
    sess_rows = (
        await db.execute(
            select(UserSession)
            .where(UserSession.user_id == user_id)
            .order_by(desc(UserSession.created_at))
            .limit(50)
        )
    ).scalars().all()
    active_sessions = [
        s
        for s in sess_rows
        if not s.is_revoked and (_ensure_utc(s.expires_at) is None or _ensure_utc(s.expires_at) > now)
    ]
    last_login_ip = sess_rows[0].ip_address if sess_rows else ""

    # Workspace & quotas
    ws = await workspace_service.get_effective_workspace(db, user_id)
    alert_threshold = max(50, min(99, int(ws.quota_alert_threshold or 80)))
    sso_enabled = bool(ws.sso_conflict_enabled)

    personal_agg = (
        await db.execute(
            select(
                func.coalesce(func.sum(LlmUsageLog.total_tokens), 0),
                func.coalesce(func.sum(LlmUsageLog.cost_usd_micros), 0),
            ).where(LlmUsageLog.user_id == user_id, LlmUsageLog.created_at >= cutoff_30d)
        )
    ).one()
    p_used_tokens = int(personal_agg[0] or 0)
    p_used_cost = round(int(personal_agg[1] or 0) / 1_000_000, 4)
    p_limit = int(user.monthly_token_quota) if user.monthly_token_quota is not None else None

    dept_name = (user.department or "默认部门").strip() or "默认部门"
    dept_quota_row = (
        await db.execute(select(DepartmentQuota).where(DepartmentQuota.department == dept_name))
    ).scalar_one_or_none()
    dept_user_ids = list(
        (await db.execute(select(User.id).where(User.department == dept_name))).scalars().all()
    )
    if dept_user_ids:
        dept_agg = (
            await db.execute(
                select(
                    func.coalesce(func.sum(LlmUsageLog.total_tokens), 0),
                    func.coalesce(func.sum(LlmUsageLog.cost_usd_micros), 0),
                ).where(
                    LlmUsageLog.user_id.in_(dept_user_ids),
                    LlmUsageLog.created_at >= cutoff_30d,
                )
            )
        ).one()
        d_used_tokens = int(dept_agg[0] or 0)
        d_used_cost = round(int(dept_agg[1] or 0) / 1_000_000, 4)
    else:
        d_used_tokens = 0
        d_used_cost = 0.0
    d_limit = (
        int(dept_quota_row.monthly_token_quota)
        if dept_quota_row and dept_quota_row.monthly_token_quota is not None
        else None
    )
    d_budget = (
        float(dept_quota_row.monthly_budget_usd)
        if dept_quota_row and dept_quota_row.monthly_budget_usd is not None
        else None
    )
    d_threshold = (
        int(dept_quota_row.alert_threshold or alert_threshold)
        if dept_quota_row
        else alert_threshold
    )

    ws_agg = (
        await db.execute(
            select(
                func.coalesce(func.sum(LlmUsageLog.total_tokens), 0),
                func.coalesce(func.sum(LlmUsageLog.cost_usd_micros), 0),
            ).where(LlmUsageLog.created_at >= cutoff_30d)
        )
    ).one()
    w_used_tokens = int(ws_agg[0] or 0)
    w_used_cost = round(int(ws_agg[1] or 0) / 1_000_000, 4)
    w_limit = max(1, int(ws.monthly_token_quota or 68_000_000))
    w_budget = float(ws.monthly_budget_usd) if ws.monthly_budget_usd is not None else None

    # Security posture & checklist
    using_default_password = False
    if user.username == settings.default_admin_username:
        using_default_password = await verify_password(
            settings.default_admin_password, user.password_hash
        )
    email_ok = bool((user.email or "").strip())
    pwd_ok = not using_default_password and bool(user.password_updated_at)
    pwd_hint = (
        "当前仍在使用系统默认初始密码，请立即修改密码"
        if using_default_password
        else (
            "已自主更新密码，账号凭据安全"
            if user.password_updated_at
            else "尚未记录自主改密时间，建议定期轮换密码"
        )
    )
    sessions_ok = len(active_sessions) <= 2

    checklist = [
        {
            "key": "email",
            "label": "已绑定企业邮箱",
            "ok": email_ok,
            "hint": user.email if email_ok else "请在基本资料中填写企业邮箱",
            "points": 20,
        },
        {
            "key": "password",
            "label": "已更新默认/初始密码",
            "ok": pwd_ok,
            "hint": pwd_hint,
            "points": 35,
        },
        {
            "key": "sso",
            "label": "单点登录冲突保护已启用",
            "ok": sso_enabled,
            "hint": "由当前工作空间统一管控" if sso_enabled else "当前空间未启用单点冲突保护",
            "points": 25,
        },
        {
            "key": "sessions",
            "label": "活跃设备会话数量正常",
            "ok": sessions_ok,
            "hint": f"当前共 {len(active_sessions)} 个未失效会话",
            "points": 20,
        },
    ]
    security_score = sum(
        item["points"]
        for item in checklist
        if item["ok"]
    )
    if using_default_password:
        security_score = min(security_score, 45)
    elif not user.password_updated_at:
        security_score += 20

    # Personal assets
    data_stats = await user_service.get_user_data_stats(db, user_id)
    folder_count = (
        await db.execute(
            select(func.count())
            .select_from(ConversationFolder)
            .where(ConversationFolder.user_id == user_id)
        )
    ).scalar() or 0
    artifact_count = (
        await db.execute(
            select(func.count()).select_from(Artifact).where(Artifact.user_id == user_id)
        )
    ).scalar() or 0
    prompt_count = (
        await db.execute(
            select(func.count())
            .select_from(PromptTemplate)
            .where(PromptTemplate.owner_id == user_id)
        )
    ).scalar() or 0
    api_key_total = (
        await db.execute(
            select(func.count())
            .select_from(ApiKey)
            .where(ApiKey.user_id == user_id, ApiKey.owner_type == "personal")
        )
    ).scalar() or 0
    api_key_active = (
        await db.execute(
            select(func.count())
            .select_from(ApiKey)
            .where(
                ApiKey.user_id == user_id,
                ApiKey.owner_type == "personal",
                ApiKey.status == "active",
            )
        )
    ).scalar() or 0
    kbs = await user_service.list_user_knowledge_bases(db, user_id)

    # Permission groups view
    user_perms_set = set(user_pub["permissions"])
    is_super = bool(user_pub["is_super_admin"])
    perm_groups_out: list[dict[str, Any]] = []
    for grp in PERM_GROUPS:
        items = grp.get("perms", [])
        if is_super:
            owned = [{"key": p["key"], "label": p["label"]} for p in items]
        else:
            owned = [
                {"key": p["key"], "label": p["label"]}
                for p in items
                if p["key"] in user_perms_set
            ]
        if owned:
            perm_groups_out.append(
                {
                    "group": grp["group"],
                    "label": grp["label"],
                    "perms": owned,
                }
            )

    return {
        "user": user_pub,
        "security": {
            "password_updated_at": user_pub["password_updated_at"],
            "using_default_password": using_default_password,
            "active_sessions_count": len(active_sessions),
            "sso_conflict_enabled": sso_enabled,
            "last_login_ip": last_login_ip,
            "security_score": min(100, security_score),
            "checklist": [
                {
                    "key": c["key"],
                    "label": c["label"],
                    "ok": c["ok"],
                    "hint": c["hint"],
                }
                for c in checklist
            ],
        },
        "quota": {
            "personal": {
                "used_tokens_30d": p_used_tokens,
                "used_cost_usd_30d": p_used_cost,
                "monthly_token_quota": p_limit,
                "percent": _quota_pct(p_used_tokens, p_limit),
                "quota_enforce": bool(user.quota_enforce),
                "status": _quota_status(p_used_tokens, p_limit, alert_threshold),
            },
            "department": {
                "department": dept_name,
                "used_tokens_30d": d_used_tokens,
                "used_cost_usd_30d": d_used_cost,
                "monthly_token_quota": d_limit,
                "monthly_budget_usd": d_budget,
                "percent": _quota_pct(d_used_tokens, d_limit),
                "quota_enforce": bool(dept_quota_row.quota_enforce) if dept_quota_row else False,
                "alert_threshold": d_threshold,
                "status": _quota_status(d_used_tokens, d_limit, d_threshold),
            },
            "workspace": {
                "workspace_id": ws.id,
                "workspace_name": ws.name,
                "used_tokens_30d": w_used_tokens,
                "used_cost_usd_30d": w_used_cost,
                "monthly_token_quota": w_limit,
                "monthly_budget_usd": w_budget,
                "percent": _quota_pct(w_used_tokens, w_limit),
                "quota_enforce": bool(ws.quota_enforce),
                "alert_threshold": alert_threshold,
                "status": _quota_status(w_used_tokens, w_limit, alert_threshold),
            },
        },
        "assets": {
            **data_stats,
            "folder_count": int(folder_count),
            "artifact_count": int(artifact_count),
            "prompt_count": int(prompt_count),
            "personal_api_key_count": int(api_key_total),
            "personal_api_key_active_count": int(api_key_active),
            "kb_count": len(kbs),
        },
        "knowledge_bases": kbs,
        "permission_groups": perm_groups_out,
        "is_all_permissions": is_super,
        "runtime_limits": {
            "max_avatar_size_mb": int(settings.max_avatar_size_mb),
        },
    }


async def get_profile_usage(
    db: AsyncSession, user_id: str, *, days: int = 30
) -> dict[str, Any]:
    window = max(7, min(90, int(days)))
    now = datetime.now(UTC)
    today = now.date()
    start_day = today - timedelta(days=window - 1)
    start_dt = datetime(start_day.year, start_day.month, start_day.day, tzinfo=UTC)
    prev_start_dt = start_dt - timedelta(days=window)

    rows = (
        await db.execute(
            select(LlmUsageLog)
            .where(LlmUsageLog.user_id == user_id, LlmUsageLog.created_at >= prev_start_dt)
            .order_by(LlmUsageLog.created_at.asc())
        )
    ).scalars().all()

    daily_map: dict[str, dict[str, Any]] = {}
    for offset in range(window):
        d_str = (start_day + timedelta(days=offset)).isoformat()
        daily_map[d_str] = {
            "date": d_str,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            "requests": 0,
            "cost_usd": 0.0,
        }

    total_tokens = 0
    prompt_tokens = 0
    completion_tokens = 0
    requests = 0
    error_count = 0
    cost_micros = 0
    latency_sum = 0
    ttft_sum = 0
    ttft_cnt = 0
    prev_total_tokens = 0
    model_map: dict[str, dict[str, Any]] = {}
    mode_map: dict[str, dict[str, Any]] = {}

    for r in rows:
        created = _ensure_utc(r.created_at)
        if created is None:
            continue
        tok = int(r.total_tokens or 0)
        if created < start_dt:
            prev_total_tokens += tok
            continue
        p_tok = int(r.prompt_tokens or 0)
        c_tok = int(r.completion_tokens or 0)
        c_mic = int(r.cost_usd_micros or 0)

        total_tokens += tok
        prompt_tokens += p_tok
        completion_tokens += c_tok
        requests += 1
        cost_micros += c_mic
        latency_sum += int(r.latency_ms or 0)
        if int(r.ttft_ms or 0) > 0:
            ttft_sum += int(r.ttft_ms or 0)
            ttft_cnt += 1
        if str(r.status or "ok").lower() not in ("ok", "success"):
            error_count += 1

        day_key = created.date().isoformat()
        if day_key in daily_map:
            bucket = daily_map[day_key]
            bucket["prompt_tokens"] += p_tok
            bucket["completion_tokens"] += c_tok
            bucket["total_tokens"] += tok
            bucket["requests"] += 1
            bucket["cost_usd"] = round(bucket["cost_usd"] + c_mic / 1_000_000, 6)

        m_name = (r.model or "unknown").strip() or "unknown"
        m_entry = model_map.setdefault(
            m_name,
            {"model": m_name, "total_tokens": 0, "requests": 0, "cost_usd_micros": 0},
        )
        m_entry["total_tokens"] += tok
        m_entry["requests"] += 1
        m_entry["cost_usd_micros"] += c_mic

        mode_key = (r.mode or "agent").strip() or "agent"
        md_entry = mode_map.setdefault(
            mode_key,
            {
                "mode": mode_key,
                "label": audit_service.TRACE_MODE_LABELS.get(mode_key, mode_key),
                "total_tokens": 0,
                "requests": 0,
            },
        )
        md_entry["total_tokens"] += tok
        md_entry["requests"] += 1

    delta_pct: float | None = None
    if prev_total_tokens > 0:
        delta_pct = round(((total_tokens - prev_total_tokens) / prev_total_tokens) * 100, 1)

    by_model = sorted(model_map.values(), key=lambda x: x["total_tokens"], reverse=True)
    for item in by_model:
        item["share_pct"] = (
            round((item["total_tokens"] / total_tokens) * 100, 1) if total_tokens > 0 else 0.0
        )
        item["cost_usd"] = round(item.pop("cost_usd_micros") / 1_000_000, 4)

    by_mode = sorted(mode_map.values(), key=lambda x: x["total_tokens"], reverse=True)

    return {
        "days": window,
        "summary": {
            "total_tokens": total_tokens,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "requests": requests,
            "error_count": error_count,
            "error_rate": round((error_count / requests) * 100, 1) if requests > 0 else 0.0,
            "cost_usd": round(cost_micros / 1_000_000, 4),
            "avg_latency_ms": round(latency_sum / requests) if requests > 0 else 0,
            "avg_ttft_ms": round(ttft_sum / ttft_cnt) if ttft_cnt > 0 else 0,
            "prev_total_tokens": prev_total_tokens,
            "delta_tokens_pct": delta_pct,
        },
        "daily": list(daily_map.values()),
        "by_model": by_model,
        "by_mode": by_mode,
    }


async def list_personal_security_logs(
    db: AsyncSession, user_id: str, *, limit: int = 30, action: str = ""
) -> list[dict[str, Any]]:
    stmt = select(AuditLog).where(AuditLog.user_id == user_id)
    act = (action or "").strip()
    if act:
        if act == "auth.login":
            stmt = stmt.where(
                AuditLog.action.in_(
                    ("auth.login", "auth.force_login", "auth.login_failed", "auth.login_locked")
                )
            )
        elif act.endswith("."):
            stmt = stmt.where(AuditLog.action.like(f"{act}%"))
        else:
            stmt = stmt.where(AuditLog.action == act)
    stmt = stmt.order_by(desc(AuditLog.created_at), desc(AuditLog.id)).limit(
        max(1, min(100, int(limit)))
    )
    rows = (await db.execute(stmt)).scalars().all()
    return [audit_service._serialize_audit_log(r) for r in rows]


async def export_personal_data(db: AsyncSession, user_id: str) -> dict[str, Any]:
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not user:
        raise NotFoundError("用户不存在")

    memories = (
        await db.execute(
            select(MemoryFact)
            .where(MemoryFact.user_id == user_id)
            .order_by(desc(MemoryFact.updated_at))
        )
    ).scalars().all()
    folders = (
        await db.execute(
            select(ConversationFolder)
            .where(ConversationFolder.user_id == user_id)
            .order_by(ConversationFolder.sort_order.asc(), ConversationFolder.created_at.asc())
        )
    ).scalars().all()
    convs = (
        await db.execute(
            select(Conversation)
            .where(Conversation.user_id == user_id)
            .order_by(desc(Conversation.updated_at))
        )
    ).scalars().all()
    data_stats = await user_service.get_user_data_stats(db, user_id)

    return {
        "exported_at": datetime.now(UTC).isoformat(),
        "user": auth_service.user_to_public(user),
        "preferences": user.preferences if isinstance(user.preferences, dict) else {},
        "memories": [
            {
                "id": m.id,
                "content": m.content,
                "updated_at": m.updated_at.isoformat() if m.updated_at else "",
            }
            for m in memories
        ],
        "folders": [
            {
                "id": f.id,
                "name": f.name,
                "description": f.description,
                "default_mode": f.default_mode,
                "created_at": f.created_at.isoformat() if f.created_at else "",
            }
            for f in folders
        ],
        "conversations": [
            {
                "id": c.id,
                "title": c.title,
                "folder_id": c.folder_id,
                "mode": c.mode,
                "is_pinned": bool(c.is_pinned),
                "is_archived": bool(c.is_archived),
                "created_at": c.created_at.isoformat() if c.created_at else "",
                "updated_at": c.updated_at.isoformat() if c.updated_at else "",
            }
            for c in convs
        ],
        "assets_summary": data_stats,
    }
