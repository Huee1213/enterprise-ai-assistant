"""Agent Profile orchestration service: CRUD, ACL, versioning, templates, import/export, observability, and runtime config merge."""

from __future__ import annotations

import copy
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BadRequestError, ForbiddenError, NotFoundError
from app.core.permissions import PERM_AGENT_CONFIG
from app.models.audit import LlmUsageLog
from app.models.chat import Conversation, ConversationFolder
from app.models.config import McpServer
from app.models.knowledge import KnowledgeBase
from app.models.platform import AgentProfile, AgentVersion, EvalRun, PromptTemplate
from app.models.user import User
from app.services import config_service, retrieval_service, workspace_service

ALLOWED_AGENT_ICONS: tuple[str, ...] = (
    "bot",
    "sparkles",
    "book-open",
    "code",
    "shield",
    "database",
    "briefcase",
    "cpu",
    "globe",
    "scale",
    "wrench",
    "compass",
)

ALLOWED_AGENT_COLORS: tuple[str, ...] = (
    "neutral",
    "stone",
    "emerald",
    "sky",
    "amber",
    "violet",
    "rose",
)

AGENT_CATEGORIES: tuple[str, ...] = (
    "通用助手",
    "知识检索",
    "研发运维",
    "合规法务",
    "数据分析",
    "业务流程",
)

VISIBILITY_LABELS: dict[str, str] = {
    "public": "全员公开",
    "department": "指定部门",
    "private": "仅创建者",
}

STATUS_LABELS: dict[str, str] = {
    "active": "已发布",
    "draft": "草稿",
    "disabled": "已停用",
}

LEGACY_TOOL_ALIASES: dict[str, str] = {
    "kb_hybrid_search": "knowledge_search",
    "searxng_web_search": "web_search",
}

BUILTIN_TOOLS_META: tuple[dict[str, str], ...] = (
    {
        "id": "knowledge_search",
        "name": "企业知识库混合检索",
        "description": "在当前用户有权限的知识库中执行 pgvector 向量 + BM25 全文 + 重排检索。",
        "config_key": "enable_knowledge_search",
    },
    {
        "id": "web_search",
        "name": "SearXNG 联网元搜索",
        "description": "通过企业自托管 SearXNG 搜索引擎检索实时网页信息。",
        "config_key": "enable_web_search",
    },
    {
        "id": "summarize_text",
        "name": "长文本结构化摘要",
        "description": "调用当前模型对较长文本生成简洁、准确的简体中文结构化摘要。",
        "config_key": "enable_summarize",
    },
    {
        "id": "get_current_time",
        "name": "获取当前时间与时区",
        "description": "返回服务器当前日期、时间与时区信息，辅助时效性问答。",
        "config_key": "enable_time_tool",
    },
)

BUILTIN_TOOL_IDS: frozenset[str] = frozenset(t["id"] for t in BUILTIN_TOOLS_META)

AGENT_TEMPLATES: tuple[dict[str, Any], ...] = (
    {
        "id": "enterprise-qa",
        "name": "全能知识助手",
        "category": "通用助手",
        "role_label": "General",
        "icon": "sparkles",
        "color": "neutral",
        "description": "自动路由多知识库混合检索、联网元搜索与常用工具，兼顾准确率与响应速度。",
        "temperature": 0.35,
        "max_rounds": 5,
        "retrieval_mode": "hybrid",
        "top_k": 8,
        "vector_weight": 0.65,
        "rrf_k": 60,
        "score_threshold": 0.0,
        "use_rerank": True,
        "strict_citation": False,
        "tools": ["knowledge_search", "web_search", "get_current_time"],
        "hitl_tools": [],
        "system_prompt": (
            "你是企业 AI 知识助手。优先依据企业知识库回答并标注引用切片编号；"
            "涉及实时外部信息时可调用联网搜索；回答结构清晰、简洁准确。"
        ),
        "welcome_message": "你好！我可以帮你检索企业知识库、整理文档要点或查询最新外部资讯。",
        "starter_prompts": [
            "帮我总结最近上传的核心制度文档要点",
            "对比两个方案的优缺点并输出表格",
            "今天有哪些值得关注的行业动态？",
        ],
    },
    {
        "id": "compliance-reviewer",
        "name": "制度合规审查专员",
        "category": "合规法务",
        "role_label": "Compliance",
        "icon": "shield",
        "color": "amber",
        "description": "严格依据内部制度与合同规范进行审查，无依据时拒答，避免臆测。",
        "temperature": 0.1,
        "max_rounds": 4,
        "retrieval_mode": "hybrid",
        "top_k": 10,
        "vector_weight": 0.55,
        "rrf_k": 60,
        "score_threshold": 0.0,
        "use_rerank": True,
        "strict_citation": True,
        "tools": ["knowledge_search", "summarize_text"],
        "hitl_tools": [],
        "system_prompt": (
            "你是企业合规与制度审查专员。所有结论必须严格基于企业知识库中的正式条款，"
            "逐条标注来源文档与引用编号；若知识库中无明确规定，请直接说明「暂未查到相关条款」，"
            "切勿自行编造。输出建议包含：合规结论、依据条款、潜在风险与整改建议。"
        ),
        "welcome_message": "请贴出待审查的条款或制度问题，我将严格依据企业知识库进行合规核对。",
        "starter_prompts": [
            "请核查这份差旅报销申请是否符合最新标准",
            "合同付款周期与法务红线有哪些冲突点？",
            "梳理信息安全分级管控的核心要求",
        ],
    },
    {
        "id": "devops-troubleshooter",
        "name": "研发排障工程师",
        "category": "研发运维",
        "role_label": "DevOps",
        "icon": "wrench",
        "color": "sky",
        "description": "面向架构文档、故障手册与日志排查，输出可执行的根因分析与修复步骤。",
        "temperature": 0.2,
        "max_rounds": 8,
        "retrieval_mode": "hybrid",
        "top_k": 8,
        "vector_weight": 0.5,
        "rrf_k": 50,
        "score_threshold": 0.0,
        "use_rerank": True,
        "strict_citation": False,
        "tools": ["knowledge_search", "web_search", "get_current_time"],
        "hitl_tools": [],
        "system_prompt": (
            "你是资深研发与运维排障工程师。结合企业技术文档与排查手册定位问题，"
            "按「现象确认 → 根因假设 → 排查命令/检查项 → 修复建议 → 回滚与验证」结构输出，"
            "必要时补充官方文档或最新安全通告。"
        ),
        "welcome_message": "把报错日志、现象或架构疑问发给我，我们一起快速定位根因。",
        "starter_prompts": [
            "分析这段接口超时日志并给出排查顺序",
            "查询内部数据库迁移与回滚规范",
            "帮我起草一次线上 P1 故障复盘模板",
        ],
    },
    {
        "id": "doc-writer",
        "name": "会议纪要与文案专员",
        "category": "通用助手",
        "role_label": "Writer",
        "icon": "book-open",
        "color": "emerald",
        "description": "专注长文档提炼、会议纪要结构化、周报与对外公告润色。",
        "temperature": 0.55,
        "max_rounds": 3,
        "retrieval_mode": "vector",
        "top_k": 6,
        "vector_weight": 0.75,
        "rrf_k": 60,
        "score_threshold": 0.0,
        "use_rerank": True,
        "strict_citation": False,
        "tools": ["knowledge_search", "summarize_text"],
        "hitl_tools": [],
        "system_prompt": (
            "你是企业高级文案与会议纪要助手。擅长将杂乱讨论提炼为包含"
            "「核心结论、决策事项、待办清单（负责人/截止时间）、风险阻塞」的结构化内容，"
            "行文克制专业，符合企业书面表达习惯。"
        ),
        "welcome_message": "发送会议记录、素材要点或草稿，我来帮你提炼成清晰的纪要或专业文案。",
        "starter_prompts": [
            "将这段会议转写整理为决策与待办清单",
            "把技术变更说明改写为面向业务方的公告",
            "基于本周要点生成一份简洁的项目周报",
        ],
    },
    {
        "id": "data-analyst",
        "name": "经营数据分析顾问",
        "category": "数据分析",
        "role_label": "Analyst",
        "icon": "database",
        "color": "violet",
        "description": "协助指标口径查询、异常归因拆解与管理层汇报摘要生成。",
        "temperature": 0.25,
        "max_rounds": 6,
        "retrieval_mode": "hybrid",
        "top_k": 8,
        "vector_weight": 0.6,
        "rrf_k": 60,
        "score_threshold": 0.0,
        "use_rerank": True,
        "strict_citation": True,
        "tools": ["knowledge_search", "summarize_text", "get_current_time"],
        "hitl_tools": [],
        "system_prompt": (
            "你是企业经营数据分析顾问。回答前先核对知识库中的指标口径定义，"
            "使用结构化维度拆解同比/环比波动，明确区分事实数据与推测假设，"
            "并给出可落地的下一步核验建议。"
        ),
        "welcome_message": "请提供关注的业务指标、时间窗口或报表摘要，我来协助口径核对与归因分析。",
        "starter_prompts": [
            "核对月度活跃用户与留存率的标准计算口径",
            "拆解本季度转化率下降的可能原因维度",
            "提炼这份经营周报的三个核心洞察",
        ],
    },
    {
        "id": "workflow-assistant",
        "name": "业务流程与工单助理",
        "category": "业务流程",
        "role_label": "Operations",
        "icon": "briefcase",
        "color": "rose",
        "description": "面向审批流指导、客服话术与高危外部动作（HITL 确认）的业务执行助手。",
        "temperature": 0.3,
        "max_rounds": 6,
        "retrieval_mode": "hybrid",
        "top_k": 6,
        "vector_weight": 0.65,
        "rrf_k": 60,
        "score_threshold": 0.0,
        "use_rerank": True,
        "strict_citation": True,
        "tools": ["knowledge_search", "get_current_time"],
        "hitl_tools": [],
        "system_prompt": (
            "你是企业业务流程与工单助理。优先引用 SOP 手册说明操作步骤与审批节点；"
            "任何涉及外发通知、修改数据或工单流转的动作均须经过人工审批确认。"
        ),
        "welcome_message": "请问需要办理哪项流程或查询哪个 SOP？我会按步骤指引并协助处理。",
        "starter_prompts": [
            "新员工入职需要完成哪些系统权限申请？",
            "供应商准入审批需要准备哪些材料？",
            "客户升级投诉的标准响应时限与流程是什么？",
        ],
    },
)


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _iso(dt: datetime | None) -> str:
    return dt.isoformat() if dt else ""


def normalize_visibility(raw: str | None) -> str:
    val = str(raw or "").strip()
    lower = val.lower()
    if not val or lower in {"public", "all"} or val in {"全员默认", "全员可见", "全员公开", "公开"}:
        return "public"
    if lower == "department" or "部门" in val:
        return "department"
    if lower in {"private", "owner"} or val in {"仅创建者", "私有", "仅自己"}:
        return "private"
    return "public"


def normalize_status(raw: str | None, *, default: str = "active") -> str:
    val = str(raw or "").strip().lower()
    if val in {"active", "draft", "disabled"}:
        return val
    return default


def normalize_icon(raw: str | None) -> str:
    val = str(raw or "bot").strip().lower()
    return val if val in ALLOWED_AGENT_ICONS else "bot"


def normalize_color(raw: str | None) -> str:
    val = str(raw or "neutral").strip().lower()
    return val if val in ALLOWED_AGENT_COLORS else "neutral"


def normalize_str_list(raw: Any, *, limit: int = 50, max_len: int = 120) -> list[str]:
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for item in raw:
        val = str(item or "").strip()[:max_len]
        if val and val not in seen:
            seen.add(val)
            out.append(val)
            if len(out) >= limit:
                break
    return out


def normalize_tool_ids(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for item in raw:
        name = str(item or "").strip()[:120]
        if not name:
            continue
        canonical = LEGACY_TOOL_ALIASES.get(name, name)
        if canonical not in seen:
            seen.add(canonical)
            out.append(canonical)
    return out


def normalize_starter_prompts(raw: Any) -> list[str]:
    return normalize_str_list(raw, limit=6, max_len=160)


def normalize_retrieval_mode(raw: str | None) -> str:
    val = str(raw or "hybrid").strip().lower()
    return val if val in {"hybrid", "vector", "keyword"} else "hybrid"


def _has_manage_permission(user: dict[str, Any] | None) -> bool:
    if not user:
        return False
    if bool(user.get("is_super_admin")) or user.get("role") == "super_admin":
        return True
    perms = set(user.get("permissions") or [])
    return PERM_AGENT_CONFIG in perms


def can_user_access_agent(agent: AgentProfile, user: dict[str, Any] | None) -> bool:
    """Check runtime / picker visibility ACL for an AgentProfile."""
    if agent.status != "active":
        return False
    vis = normalize_visibility(agent.visibility)
    if vis == "public":
        return True
    if not user:
        return False
    is_super = bool(user.get("is_super_admin")) or user.get("role") == "super_admin"
    if is_super:
        return True
    uid = str(user.get("user_id") or user.get("id") or "")
    if uid and agent.created_by and agent.created_by == uid:
        return True
    if vis == "department":
        user_dept = str(user.get("department") or "").strip()
        allowed_depts = {
            str(d).strip()
            for d in (
                agent.allowed_departments if isinstance(agent.allowed_departments, list) else []
            )
            if str(d).strip()
        }
        return bool(user_dept and user_dept in allowed_depts)
    return False


def _build_version_snapshot(a: AgentProfile) -> dict[str, Any]:
    return {
        "name": a.name,
        "role_label": a.role_label,
        "description": a.description,
        "icon": a.icon or "bot",
        "color": a.color or "neutral",
        "category": a.category or "通用助手",
        "tags": list(a.tags) if isinstance(a.tags, list) else [],
        "model": a.model,
        "temperature": float(a.temperature),
        "max_tokens": a.max_tokens,
        "max_rounds": int(a.max_rounds),
        "retrieval_mode": normalize_retrieval_mode(a.retrieval_mode),
        "top_k": int(a.top_k),
        "vector_weight": float(a.vector_weight if a.vector_weight is not None else 0.65),
        "rrf_k": int(a.rrf_k or 60),
        "score_threshold": float(a.score_threshold or 0.0),
        "use_rerank": bool(a.use_rerank),
        "rerank_model": a.rerank_model or "bge-reranker-v2-m3",
        "system_prompt": a.system_prompt or "",
        "strict_citation": bool(a.strict_citation),
        "welcome_message": a.welcome_message or "",
        "starter_prompts": list(a.starter_prompts) if isinstance(a.starter_prompts, list) else [],
        "prompt_template_id": a.prompt_template_id,
        "kb_ids": list(a.kb_ids) if isinstance(a.kb_ids, list) else [],
        "mcp_ids": list(a.mcp_ids) if isinstance(a.mcp_ids, list) else [],
        "tools": normalize_tool_ids(a.tools if isinstance(a.tools, list) else []),
        "hitl_tools": normalize_tool_ids(a.hitl_tools if isinstance(a.hitl_tools, list) else []),
        "visibility": normalize_visibility(a.visibility),
        "allowed_departments": (
            list(a.allowed_departments) if isinstance(a.allowed_departments, list) else []
        ),
        "require_hitl": bool(a.require_hitl),
    }


def _apply_snapshot(a: AgentProfile, snap: dict[str, Any]) -> None:
    if not isinstance(snap, dict):
        return
    if "name" in snap and str(snap["name"]).strip():
        a.name = str(snap["name"]).strip()[:120]
    if "role_label" in snap:
        a.role_label = str(snap["role_label"] or "Custom")[:80]
    if "description" in snap:
        a.description = str(snap["description"] or "")
    if "icon" in snap:
        a.icon = normalize_icon(snap["icon"])
    if "color" in snap:
        a.color = normalize_color(snap["color"])
    if "category" in snap:
        a.category = str(snap["category"] or "通用助手")[:60]
    if "tags" in snap:
        a.tags = normalize_str_list(snap["tags"], limit=20, max_len=40)
    if "model" in snap and str(snap["model"]).strip():
        a.model = str(snap["model"]).strip()[:120]
    if "temperature" in snap and snap["temperature"] is not None:
        a.temperature = max(0.0, min(2.0, float(snap["temperature"])))
    if "max_tokens" in snap:
        a.max_tokens = int(snap["max_tokens"]) if snap["max_tokens"] is not None else None
    if "max_rounds" in snap and snap["max_rounds"] is not None:
        a.max_rounds = max(1, min(20, int(snap["max_rounds"])))
    if "retrieval_mode" in snap:
        a.retrieval_mode = normalize_retrieval_mode(snap["retrieval_mode"])
    if "top_k" in snap and snap["top_k"] is not None:
        a.top_k = max(1, min(30, int(snap["top_k"])))
    if "vector_weight" in snap and snap["vector_weight"] is not None:
        a.vector_weight = max(0.0, min(1.0, float(snap["vector_weight"])))
    if "rrf_k" in snap and snap["rrf_k"] is not None:
        a.rrf_k = max(1, min(200, int(snap["rrf_k"])))
    if "score_threshold" in snap and snap["score_threshold"] is not None:
        a.score_threshold = max(0.0, min(1.0, float(snap["score_threshold"])))
    if "use_rerank" in snap and snap["use_rerank"] is not None:
        a.use_rerank = bool(snap["use_rerank"])
    if "rerank_model" in snap:
        a.rerank_model = str(snap["rerank_model"] or "bge-reranker-v2-m3")[:120]
    if "system_prompt" in snap:
        a.system_prompt = str(snap["system_prompt"] or "")
    if "strict_citation" in snap and snap["strict_citation"] is not None:
        a.strict_citation = bool(snap["strict_citation"])
    if "welcome_message" in snap:
        a.welcome_message = str(snap["welcome_message"] or "")
    if "starter_prompts" in snap:
        a.starter_prompts = normalize_starter_prompts(snap["starter_prompts"])
    if "prompt_template_id" in snap:
        a.prompt_template_id = str(snap["prompt_template_id"]).strip() or None
    if "kb_ids" in snap:
        a.kb_ids = normalize_str_list(snap["kb_ids"], limit=50, max_len=64)
    if "mcp_ids" in snap:
        a.mcp_ids = normalize_str_list(snap["mcp_ids"], limit=50, max_len=64)
    if "tools" in snap:
        a.tools = normalize_tool_ids(snap["tools"])
    if "hitl_tools" in snap:
        a.hitl_tools = normalize_tool_ids(snap["hitl_tools"])
        a.require_hitl = len(a.hitl_tools) > 0
    if "visibility" in snap and not a.is_default:
        a.visibility = normalize_visibility(snap["visibility"])
    if "allowed_departments" in snap:
        a.allowed_departments = normalize_str_list(snap["allowed_departments"], limit=50, max_len=100)


def serialize_agent_version(v: AgentVersion) -> dict[str, Any]:
    snap = v.snapshot if isinstance(v.snapshot, dict) else {}
    return {
        "id": v.id,
        "agent_id": v.agent_id,
        "version": int(v.version),
        "status": v.status or "published",
        "author_id": v.author_id,
        "author_name": v.author_name or "",
        "note": v.note or "",
        "snapshot": snap,
        "summary": {
            "model": str(snap.get("model") or ""),
            "temperature": snap.get("temperature"),
            "kb_count": len(snap.get("kb_ids") or []) if isinstance(snap.get("kb_ids"), list) else 0,
            "mcp_count": len(snap.get("mcp_ids") or [])
            if isinstance(snap.get("mcp_ids"), list)
            else 0,
            "tool_count": len(snap.get("tools") or []) if isinstance(snap.get("tools"), list) else 0,
            "hitl_count": len(snap.get("hitl_tools") or [])
            if isinstance(snap.get("hitl_tools"), list)
            else 0,
        },
        "created_at": _iso(v.created_at),
    }


def serialize_agent(
    a: AgentProfile,
    *,
    kb_name_map: dict[str, str] | None = None,
    mcp_name_map: dict[str, str] | None = None,
    stats: dict[str, Any] | None = None,
    version_count: int = 0,
) -> dict[str, Any]:
    kb_ids = list(a.kb_ids) if isinstance(a.kb_ids, list) else []
    mcp_ids = list(a.mcp_ids) if isinstance(a.mcp_ids, list) else []
    tools = normalize_tool_ids(a.tools if isinstance(a.tools, list) else [])
    hitl_tools = normalize_tool_ids(a.hitl_tools if isinstance(a.hitl_tools, list) else [])
    vis = normalize_visibility(a.visibility)
    st = stats or {}
    return {
        "id": a.id,
        "name": a.name,
        "role_label": a.role_label or "Custom",
        "description": a.description or "",
        "icon": normalize_icon(a.icon),
        "color": normalize_color(a.color),
        "category": a.category or "通用助手",
        "tags": list(a.tags) if isinstance(a.tags, list) else [],
        "model": a.model,
        "temperature": float(a.temperature if a.temperature is not None else 0.4),
        "max_tokens": a.max_tokens,
        "max_rounds": int(a.max_rounds or 5),
        "retrieval_mode": normalize_retrieval_mode(a.retrieval_mode),
        "top_k": int(a.top_k or 6),
        "vector_weight": float(a.vector_weight if a.vector_weight is not None else 0.65),
        "rrf_k": int(a.rrf_k or 60),
        "score_threshold": float(a.score_threshold or 0.0),
        "use_rerank": bool(a.use_rerank),
        "rerank_model": a.rerank_model or "bge-reranker-v2-m3",
        "system_prompt": a.system_prompt or "",
        "strict_citation": bool(a.strict_citation),
        "welcome_message": a.welcome_message or "",
        "starter_prompts": list(a.starter_prompts) if isinstance(a.starter_prompts, list) else [],
        "prompt_template_id": a.prompt_template_id,
        "kb_ids": kb_ids,
        "kb_names": [kb_name_map[k] for k in kb_ids if kb_name_map and k in kb_name_map],
        "mcp_ids": mcp_ids,
        "mcp_names": [mcp_name_map[m] for m in mcp_ids if mcp_name_map and m in mcp_name_map],
        "tools": tools,
        "hitl_tools": hitl_tools,
        "visibility": vis,
        "visibility_label": VISIBILITY_LABELS.get(vis, vis),
        "allowed_departments": (
            list(a.allowed_departments) if isinstance(a.allowed_departments, list) else []
        ),
        "require_hitl": bool(a.require_hitl or len(hitl_tools) > 0),
        "status": normalize_status(a.status),
        "status_label": STATUS_LABELS.get(normalize_status(a.status), a.status),
        "current_version": int(a.current_version or 0),
        "version_count": int(version_count),
        "published_at": _iso(a.published_at) if a.published_at else None,
        "is_default": bool(a.is_default),
        "created_by": a.created_by,
        "calls_7d": int(st.get("calls") or 0),
        "tokens_7d": int(st.get("tokens") or 0),
        "avg_latency_ms_7d": int(st.get("avg_latency_ms") or 0),
        "created_at": _iso(a.created_at),
        "updated_at": _iso(a.updated_at),
    }


async def ensure_default_agent(db: AsyncSession) -> AgentProfile:
    """Guarantee at least one default active public AgentProfile exists."""
    rows = list(
        (
            await db.execute(
                select(AgentProfile).order_by(AgentProfile.is_default.desc(), AgentProfile.created_at.asc())
            )
        )
        .scalars()
        .all()
    )
    if rows:
        for r in rows:
            if r.is_default:
                return r
        # Promote best existing candidate to default
        candidate = next(
            (r for r in rows if r.status == "active" and normalize_visibility(r.visibility) == "public"),
            None,
        ) or next((r for r in rows if r.status == "active"), rows[0])
        candidate.is_default = True
        if candidate.status != "active":
            candidate.status = "active"
        candidate.visibility = "public"
        await db.commit()
        await db.refresh(candidate)
        return candidate

    cfg = await config_service.get_effective_config(db)
    default_model = str(cfg.get("llm_model") or "gpt-4.1").strip() or "gpt-4.1"
    now = _utcnow()
    default_profile = AgentProfile(
        id=str(uuid.uuid4()),
        name="企业全能知识助手",
        role_label="Default · 全员默认",
        description="自动路由多知识库混合检索、元搜索与已授权 MCP 工具，平衡准确率与响应速度。",
        icon="sparkles",
        color="neutral",
        category="通用助手",
        tags=["默认", "全能"],
        model=default_model,
        temperature=0.35,
        max_tokens=None,
        max_rounds=5,
        retrieval_mode="hybrid",
        top_k=8,
        vector_weight=0.65,
        rrf_k=60,
        score_threshold=0.0,
        use_rerank=True,
        rerank_model="bge-reranker-v2-m3",
        system_prompt=(
            "你是企业 AI 知识助手。优先依据知识库混合检索回答并标注引用切片，"
            "外发邮件或审批类操作必须触发 HITL 确认。"
        ),
        strict_citation=False,
        welcome_message="你好！我是企业全能知识助手，可以帮你检索企业知识库、搜索实时资讯或协作起草文档。",
        starter_prompts=[
            "帮我检索知识库中的核心制度要点",
            "起草一份项目复盘会议纪要模板",
            "总结当前已上传文档的关键结论",
        ],
        kb_ids=[],
        mcp_ids=[],
        tools=["knowledge_search", "web_search", "get_current_time"],
        hitl_tools=[],
        visibility="public",
        allowed_departments=[],
        require_hitl=False,
        status="active",
        current_version=1,
        published_at=now,
        is_default=True,
    )
    db.add(default_profile)
    await db.flush()
    db.add(
        AgentVersion(
            agent_id=default_profile.id,
            version=1,
            status="published",
            author_name="system",
            note="初始默认智能体",
            snapshot=_build_version_snapshot(default_profile),
        )
    )
    await db.commit()
    await db.refresh(default_profile)
    return default_profile


async def _load_enrichment_maps(
    db: AsyncSession, agents: list[AgentProfile]
) -> tuple[dict[str, str], dict[str, str], dict[str, dict[str, Any]], dict[str, int]]:
    kb_ids = {
        str(k)
        for a in agents
        for k in (a.kb_ids if isinstance(a.kb_ids, list) else [])
        if k
    }
    mcp_ids = {
        str(m)
        for a in agents
        for m in (a.mcp_ids if isinstance(a.mcp_ids, list) else [])
        if m
    }
    agent_ids = [a.id for a in agents]

    kb_map: dict[str, str] = {}
    if kb_ids:
        kb_rows = (
            await db.execute(select(KnowledgeBase.id, KnowledgeBase.name).where(KnowledgeBase.id.in_(kb_ids)))
        ).all()
        kb_map = {str(kid): str(kname) for kid, kname in kb_rows}

    mcp_map: dict[str, str] = {}
    if mcp_ids:
        mcp_rows = (
            await db.execute(select(McpServer.id, McpServer.name).where(McpServer.id.in_(mcp_ids)))
        ).all()
        mcp_map = {str(mid): str(mname) for mid, mname in mcp_rows}

    stats_map: dict[str, dict[str, Any]] = {}
    ver_map: dict[str, int] = {}
    if agent_ids:
        since = _utcnow() - timedelta(days=7)
        logs = (
            await db.execute(
                select(
                    LlmUsageLog.agent_id,
                    LlmUsageLog.total_tokens,
                    LlmUsageLog.latency_ms,
                    LlmUsageLog.created_at,
                ).where(LlmUsageLog.agent_id.in_(agent_ids))
            )
        ).all()
        buckets: dict[str, dict[str, Any]] = {}
        for aid, tok, lat, cat in logs:
            if not aid:
                continue
            dt = _ensure_utc(cat)
            if dt is not None and dt < since:
                continue
            b = buckets.setdefault(str(aid), {"calls": 0, "tokens": 0, "lat_sum": 0})
            b["calls"] += 1
            b["tokens"] += int(tok or 0)
            b["lat_sum"] += int(lat or 0)
        for aid, b in buckets.items():
            stats_map[aid] = {
                "calls": b["calls"],
                "tokens": b["tokens"],
                "avg_latency_ms": round(b["lat_sum"] / b["calls"]) if b["calls"] else 0,
            }

        ver_rows = (
            await db.execute(
                select(AgentVersion.agent_id, func.count(AgentVersion.id))
                .where(AgentVersion.agent_id.in_(agent_ids))
                .group_by(AgentVersion.agent_id)
            )
        ).all()
        ver_map = {str(aid): int(cnt or 0) for aid, cnt in ver_rows}

    return kb_map, mcp_map, stats_map, ver_map


async def list_agent_profiles_with_summary(
    db: AsyncSession,
    user: dict[str, Any] | None = None,
    *,
    scope: str = "auto",
    status: str = "",
    category: str = "",
    visibility: str = "",
    q: str = "",
) -> dict[str, Any]:
    await ensure_default_agent(db)
    all_rows = list(
        (
            await db.execute(
                select(AgentProfile).order_by(AgentProfile.is_default.desc(), AgentProfile.created_at.asc())
            )
        )
        .scalars()
        .all()
    )

    is_manager = _has_manage_permission(user)
    effective_scope = scope.strip().lower() if scope else "auto"
    if effective_scope == "auto":
        effective_scope = "manage" if (user is None or is_manager) else "available"
    elif effective_scope == "manage" and user is not None and not is_manager:
        effective_scope = "available"

    if effective_scope == "available":
        scoped_rows = [a for a in all_rows if can_user_access_agent(a, user)]
    else:
        scoped_rows = all_rows

    kb_map, mcp_map, stats_map, ver_map = await _load_enrichment_maps(db, scoped_rows)

    summary = {
        "total": len(scoped_rows),
        "active": sum(1 for a in scoped_rows if normalize_status(a.status) == "active"),
        "draft": sum(1 for a in scoped_rows if normalize_status(a.status) == "draft"),
        "disabled": sum(1 for a in scoped_rows if normalize_status(a.status) == "disabled"),
        "hitl_enabled": sum(
            1
            for a in scoped_rows
            if isinstance(a.hitl_tools, list) and len(a.hitl_tools) > 0
        ),
        "calls_7d": sum(int(stats_map.get(a.id, {}).get("calls") or 0) for a in scoped_rows),
        "tokens_7d": sum(int(stats_map.get(a.id, {}).get("tokens") or 0) for a in scoped_rows),
    }

    st_filter = status.strip().lower()
    cat_filter = category.strip()
    vis_filter = normalize_visibility(visibility) if visibility.strip() and visibility != "all" else ""
    q_filter = q.strip().lower()

    items: list[dict[str, Any]] = []
    for a in scoped_rows:
        st_val = normalize_status(a.status)
        vis_val = normalize_visibility(a.visibility)
        if st_filter and st_filter != "all" and st_val != st_filter:
            continue
        if cat_filter and cat_filter != "all" and (a.category or "通用助手") != cat_filter:
            continue
        if vis_filter and vis_val != vis_filter:
            continue
        if q_filter:
            hay = " ".join(
                [
                    a.name or "",
                    a.role_label or "",
                    a.description or "",
                    a.model or "",
                    a.category or "",
                    " ".join(str(t) for t in (a.tags or []) if t),
                ]
            ).lower()
            if q_filter not in hay:
                continue
        items.append(
            serialize_agent(
                a,
                kb_name_map=kb_map,
                mcp_name_map=mcp_map,
                stats=stats_map.get(a.id),
                version_count=ver_map.get(a.id, 0),
            )
        )

    return {"items": items, "summary": summary}


async def list_agent_profiles(db: AsyncSession) -> list[dict[str, Any]]:
    """Backward-compatible helper returning serialized list of all AgentProfiles."""
    payload = await list_agent_profiles_with_summary(db, user=None, scope="manage")
    return list(payload["items"])


async def get_agents_meta(db: AsyncSession, user: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = await config_service.get_effective_config(db)
    ws_hitl = False
    if user and user.get("user_id"):
        try:
            ws = await workspace_service.get_effective_workspace(db, str(user["user_id"]))
            ws_hitl = bool(ws.hitl_enforced)
        except Exception:
            ws_hitl = False

    dept_rows = (
        await db.execute(select(User.department).where(User.department.is_not(None)).distinct())
    ).scalars().all()
    departments = sorted({str(d).strip() for d in dept_rows if str(d or "").strip()})

    builtin_tools = [
        {
            **t,
            "globally_enabled": bool(cfg.get(t["config_key"], True)),
        }
        for t in BUILTIN_TOOLS_META
    ]

    return {
        "builtin_tools": builtin_tools,
        "templates": [copy.deepcopy(t) for t in AGENT_TEMPLATES],
        "categories": list(AGENT_CATEGORIES),
        "icons": list(ALLOWED_AGENT_ICONS),
        "colors": list(ALLOWED_AGENT_COLORS),
        "departments": departments,
        "default_model": str(cfg.get("llm_model") or "gpt-4.1").strip() or "gpt-4.1",
        "llm_provider": str(cfg.get("llm_provider") or "openai"),
        "rerank_provider": str(cfg.get("rerank_provider") or "none"),
        "rerank_model": str(cfg.get("rerank_model") or ""),
        "enable_mcp_tools": bool(cfg.get("enable_mcp_tools", True)),
        "global_enable_hitl": bool(cfg.get("enable_hitl", True)),
        "workspace_hitl_enforced": ws_hitl,
    }


async def get_agent_row(db: AsyncSession, agent_id: str) -> AgentProfile:
    a = (
        await db.execute(select(AgentProfile).where(AgentProfile.id == agent_id))
    ).scalar_one_or_none()
    if not a:
        raise NotFoundError("智能体配置不存在", code="AGENT_NOT_FOUND")
    return a


async def get_agent_detail(
    db: AsyncSession, agent_id: str, user: dict[str, Any] | None = None
) -> dict[str, Any]:
    a = await get_agent_row(db, agent_id)
    if user is not None and not _has_manage_permission(user) and not can_user_access_agent(a, user):
        raise ForbiddenError("无权查看此智能体配置")

    kb_map, mcp_map, stats_map, ver_map = await _load_enrichment_maps(db, [a])
    versions_rows = (
        await db.execute(
            select(AgentVersion)
            .where(AgentVersion.agent_id == a.id)
            .order_by(AgentVersion.version.desc())
        )
    ).scalars().all()

    now = _utcnow()
    days_labels = [(now - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(6, -1, -1)]
    daily_map: dict[str, dict[str, Any]] = {
        d: {"date": d, "calls": 0, "tokens": 0, "errors": 0} for d in days_labels
    }
    since = now - timedelta(days=7)
    logs = (
        await db.execute(
            select(
                LlmUsageLog.total_tokens,
                LlmUsageLog.latency_ms,
                LlmUsageLog.status,
                LlmUsageLog.created_at,
            ).where(LlmUsageLog.agent_id == a.id)
        )
    ).all()
    latencies: list[int] = []
    calls_7d = 0
    tokens_7d = 0
    errors_7d = 0
    for tok, lat, st, cat in logs:
        dt = _ensure_utc(cat)
        if dt is None or dt < since:
            continue
        calls_7d += 1
        tokens_7d += int(tok or 0)
        latencies.append(int(lat or 0))
        if st not in ("ok", "interrupted"):
            errors_7d += 1
        day_key = dt.strftime("%Y-%m-%d")
        if day_key in daily_map:
            daily_map[day_key]["calls"] += 1
            daily_map[day_key]["tokens"] += int(tok or 0)
            if st not in ("ok", "interrupted"):
                daily_map[day_key]["errors"] += 1

    lat_sorted = sorted(latencies)
    p95 = lat_sorted[max(0, int((len(lat_sorted) - 1) * 0.95))] if lat_sorted else 0
    avg_lat = round(sum(latencies) / calls_7d) if calls_7d else 0

    folder_count = int(
        (
            await db.execute(
                select(func.count(ConversationFolder.id)).where(
                    ConversationFolder.default_agent_id == a.id
                )
            )
        ).scalar_one()
        or 0
    )
    conversation_count = int(
        (
            await db.execute(
                select(func.count(Conversation.id)).where(Conversation.agent_id == a.id)
            )
        ).scalar_one()
        or 0
    )
    eval_runs = (
        await db.execute(select(EvalRun.baseline_config, EvalRun.candidate_config))
    ).all()
    eval_run_count = 0
    for bc, cc in eval_runs:
        if (isinstance(bc, dict) and bc.get("agent_id") == a.id) or (
            isinstance(cc, dict) and cc.get("agent_id") == a.id
        ):
            eval_run_count += 1

    return {
        "agent": serialize_agent(
            a,
            kb_name_map=kb_map,
            mcp_name_map=mcp_map,
            stats=stats_map.get(a.id),
            version_count=ver_map.get(a.id, len(versions_rows)),
        ),
        "versions": [serialize_agent_version(v) for v in versions_rows],
        "metrics_7d": {
            "calls": calls_7d,
            "total_tokens": tokens_7d,
            "avg_latency_ms": avg_lat,
            "p95_latency_ms": p95,
            "error_count": errors_7d,
            "error_rate": round((errors_7d / calls_7d) * 100, 1) if calls_7d else 0.0,
            "daily": [daily_map[d] for d in days_labels],
        },
        "bindings": {
            "folder_count": folder_count,
            "conversation_count": conversation_count,
            "eval_run_count": eval_run_count,
        },
    }


async def _validate_optional_prompt_template(db: AsyncSession, prompt_id: str | None) -> str | None:
    clean = (prompt_id or "").strip() or None
    if not clean:
        return None
    exists = (
        await db.execute(select(PromptTemplate.id).where(PromptTemplate.id == clean))
    ).scalar_one_or_none()
    return clean if exists else None


async def create_agent_profile(
    db: AsyncSession,
    data: dict[str, Any],
    *,
    user_id: str | None,
    author_name: str = "",
) -> dict[str, Any]:
    raw_model = str(data.get("model") or "").strip()
    if not raw_model:
        cfg = await config_service.get_effective_config(db)
        raw_model = str(cfg.get("llm_model") or "gpt-4.1").strip() or "gpt-4.1"

    status_val = normalize_status(data.get("status"), default="active")
    vis_val = normalize_visibility(data.get("visibility"))
    is_def = bool(data.get("is_default", False))
    if is_def and (status_val != "active" or vis_val != "public"):
        raise BadRequestError("默认智能体必须为已发布且全员公开状态", code="AGENT_INVALID_DEFAULT")

    raw_tools = data.get("tools")
    tools = (
        normalize_tool_ids(raw_tools)
        if isinstance(raw_tools, list)
        else ["knowledge_search", "web_search", "get_current_time"]
    )
    hitl_tools = normalize_tool_ids(data.get("hitl_tools") or [])
    prompt_tpl_id = await _validate_optional_prompt_template(db, data.get("prompt_template_id"))
    now = _utcnow()

    if is_def:
        await db.execute(update(AgentProfile).values(is_default=False))

    profile = AgentProfile(
        id=str(uuid.uuid4()),
        name=str(data["name"]).strip()[:120],
        role_label=str(data.get("role_label") or "Custom")[:80],
        description=str(data.get("description") or ""),
        icon=normalize_icon(data.get("icon")),
        color=normalize_color(data.get("color")),
        category=str(data.get("category") or "通用助手")[:60],
        tags=normalize_str_list(data.get("tags"), limit=20, max_len=40),
        model=raw_model[:120],
        temperature=max(0.0, min(2.0, float(data.get("temperature", 0.4)))),
        max_tokens=int(data["max_tokens"]) if data.get("max_tokens") is not None else None,
        max_rounds=max(1, min(20, int(data.get("max_rounds", 5)))),
        retrieval_mode=normalize_retrieval_mode(data.get("retrieval_mode")),
        top_k=max(1, min(30, int(data.get("top_k", 6)))),
        vector_weight=max(0.0, min(1.0, float(data.get("vector_weight", 0.65)))),
        rrf_k=max(1, min(200, int(data.get("rrf_k", 60)))),
        score_threshold=max(0.0, min(1.0, float(data.get("score_threshold", 0.0)))),
        use_rerank=bool(data.get("use_rerank", True)),
        rerank_model=str(data.get("rerank_model") or "bge-reranker-v2-m3")[:120],
        system_prompt=str(data.get("system_prompt") or ""),
        strict_citation=bool(data.get("strict_citation", False)),
        welcome_message=str(data.get("welcome_message") or ""),
        starter_prompts=normalize_starter_prompts(data.get("starter_prompts")),
        prompt_template_id=prompt_tpl_id,
        kb_ids=normalize_str_list(data.get("kb_ids"), limit=50, max_len=64),
        mcp_ids=normalize_str_list(data.get("mcp_ids"), limit=50, max_len=64),
        tools=tools,
        hitl_tools=hitl_tools,
        visibility=vis_val,
        allowed_departments=normalize_str_list(data.get("allowed_departments"), limit=50, max_len=100),
        require_hitl=bool(data.get("require_hitl", len(hitl_tools) > 0)),
        status=status_val,
        current_version=1 if status_val == "active" else 0,
        published_at=now if status_val == "active" else None,
        is_default=is_def,
        created_by=user_id,
    )
    db.add(profile)
    await db.flush()
    if status_val == "active":
        db.add(
            AgentVersion(
                agent_id=profile.id,
                version=1,
                status="published",
                author_id=user_id,
                author_name=author_name or "",
                note="初始发布",
                snapshot=_build_version_snapshot(profile),
            )
        )
    await db.commit()
    await db.refresh(profile)
    kb_map, mcp_map, stats_map, ver_map = await _load_enrichment_maps(db, [profile])
    return serialize_agent(
        profile,
        kb_name_map=kb_map,
        mcp_name_map=mcp_map,
        stats=stats_map.get(profile.id),
        version_count=ver_map.get(profile.id, 0),
    )


async def _apply_updates_to_model(
    db: AsyncSession, a: AgentProfile, updates: dict[str, Any]
) -> None:
    if "name" in updates and updates["name"] is not None:
        clean_name = str(updates["name"]).strip()[:120]
        if not clean_name:
            raise BadRequestError("智能体名称不能为空", code="AGENT_INVALID_NAME")
        a.name = clean_name
    if "role_label" in updates and updates["role_label"] is not None:
        a.role_label = str(updates["role_label"] or "Custom")[:80]
    if "description" in updates and updates["description"] is not None:
        a.description = str(updates["description"])
    if "icon" in updates and updates["icon"] is not None:
        a.icon = normalize_icon(str(updates["icon"]))
    if "color" in updates and updates["color"] is not None:
        a.color = normalize_color(str(updates["color"]))
    if "category" in updates and updates["category"] is not None:
        a.category = str(updates["category"] or "通用助手")[:60]
    if "tags" in updates and updates["tags"] is not None:
        a.tags = normalize_str_list(updates["tags"], limit=20, max_len=40)
    if "model" in updates and updates["model"] is not None:
        raw_model = str(updates["model"]).strip()
        if raw_model:
            a.model = raw_model[:120]
    if "temperature" in updates and updates["temperature"] is not None:
        a.temperature = max(0.0, min(2.0, float(updates["temperature"])))
    if "max_tokens" in updates:
        raw_mt = updates["max_tokens"]
        if raw_mt is None or raw_mt == 0 or raw_mt == "":
            a.max_tokens = None
        else:
            a.max_tokens = max(64, min(128000, int(raw_mt)))
    if "max_rounds" in updates and updates["max_rounds"] is not None:
        a.max_rounds = max(1, min(20, int(updates["max_rounds"])))
    if "retrieval_mode" in updates and updates["retrieval_mode"] is not None:
        a.retrieval_mode = normalize_retrieval_mode(str(updates["retrieval_mode"]))
    if "top_k" in updates and updates["top_k"] is not None:
        a.top_k = max(1, min(30, int(updates["top_k"])))
    if "vector_weight" in updates and updates["vector_weight"] is not None:
        a.vector_weight = max(0.0, min(1.0, float(updates["vector_weight"])))
    if "rrf_k" in updates and updates["rrf_k"] is not None:
        a.rrf_k = max(1, min(200, int(updates["rrf_k"])))
    if "score_threshold" in updates and updates["score_threshold"] is not None:
        a.score_threshold = max(0.0, min(1.0, float(updates["score_threshold"])))
    if "use_rerank" in updates and updates["use_rerank"] is not None:
        a.use_rerank = bool(updates["use_rerank"])
    if "rerank_model" in updates and updates["rerank_model"] is not None:
        a.rerank_model = str(updates["rerank_model"] or "bge-reranker-v2-m3")[:120]
    if "system_prompt" in updates and updates["system_prompt"] is not None:
        a.system_prompt = str(updates["system_prompt"])
    if "strict_citation" in updates and updates["strict_citation"] is not None:
        a.strict_citation = bool(updates["strict_citation"])
    if "welcome_message" in updates and updates["welcome_message"] is not None:
        a.welcome_message = str(updates["welcome_message"])
    if "starter_prompts" in updates and updates["starter_prompts"] is not None:
        a.starter_prompts = normalize_starter_prompts(updates["starter_prompts"])
    if "prompt_template_id" in updates:
        a.prompt_template_id = await _validate_optional_prompt_template(
            db, updates["prompt_template_id"]
        )
    if "kb_ids" in updates and updates["kb_ids"] is not None:
        a.kb_ids = normalize_str_list(updates["kb_ids"], limit=50, max_len=64)
    if "mcp_ids" in updates and updates["mcp_ids"] is not None:
        a.mcp_ids = normalize_str_list(updates["mcp_ids"], limit=50, max_len=64)
    if "tools" in updates and updates["tools"] is not None:
        a.tools = normalize_tool_ids(updates["tools"])
    if "hitl_tools" in updates and updates["hitl_tools"] is not None:
        a.hitl_tools = normalize_tool_ids(updates["hitl_tools"])
        a.require_hitl = len(a.hitl_tools) > 0
    if "require_hitl" in updates and updates["require_hitl"] is not None:
        a.require_hitl = bool(updates["require_hitl"]) or bool(a.hitl_tools)
    if "visibility" in updates and updates["visibility"] is not None:
        next_vis = normalize_visibility(str(updates["visibility"]))
        if a.is_default and next_vis != "public":
            raise BadRequestError("默认智能体必须保持全员公开", code="AGENT_DEFAULT_PROTECTED")
        a.visibility = next_vis
    if "allowed_departments" in updates and updates["allowed_departments"] is not None:
        a.allowed_departments = normalize_str_list(
            updates["allowed_departments"], limit=50, max_len=100
        )
    if "status" in updates and updates["status"] is not None:
        next_status = normalize_status(str(updates["status"]), default=a.status)
        if a.is_default and next_status != "active":
            raise BadRequestError(
                "默认智能体不可停用或转为草稿，请先将其他智能体设为默认",
                code="AGENT_DEFAULT_PROTECTED",
            )
        a.status = next_status
        if next_status == "active" and a.published_at is None:
            a.published_at = _utcnow()
    if "is_default" in updates and updates["is_default"] is not None:
        if bool(updates["is_default"]):
            if a.status != "active" or normalize_visibility(a.visibility) != "public":
                raise BadRequestError(
                    "仅已发布且全员公开的智能体可设为默认", code="AGENT_INVALID_DEFAULT"
                )
            await db.execute(
                update(AgentProfile).where(AgentProfile.id != a.id).values(is_default=False)
            )
            a.is_default = True
        elif a.is_default:
            raise BadRequestError(
                "请通过「设为默认」将其他智能体设为默认，不可直接取消",
                code="AGENT_DEFAULT_PROTECTED",
            )


async def update_agent_profile(
    db: AsyncSession, agent_id: str, updates: dict[str, Any]
) -> dict[str, Any]:
    a = await get_agent_row(db, agent_id)
    await _apply_updates_to_model(db, a, updates)
    a.updated_at = _utcnow()
    await db.commit()
    await db.refresh(a)
    kb_map, mcp_map, stats_map, ver_map = await _load_enrichment_maps(db, [a])
    return serialize_agent(
        a,
        kb_name_map=kb_map,
        mcp_name_map=mcp_map,
        stats=stats_map.get(a.id),
        version_count=ver_map.get(a.id, 0),
    )


async def _next_version_number(db: AsyncSession, agent: AgentProfile) -> int:
    max_db = (
        await db.execute(select(func.max(AgentVersion.version)).where(AgentVersion.agent_id == agent.id))
    ).scalar_one_or_none()
    return max(int(agent.current_version or 0), int(max_db or 0)) + 1


async def publish_agent_profile(
    db: AsyncSession,
    agent_id: str,
    *,
    note: str = "",
    updates: dict[str, Any] | None = None,
    user_id: str | None = None,
    author_name: str = "",
) -> dict[str, Any]:
    a = await get_agent_row(db, agent_id)
    if updates:
        filtered = {k: v for k, v in updates.items() if k not in ("status", "is_default")}
        await _apply_updates_to_model(db, a, filtered)
    next_ver = await _next_version_number(db, a)
    now = _utcnow()
    a.status = "active"
    a.current_version = next_ver
    a.published_at = now
    a.updated_at = now
    ver = AgentVersion(
        agent_id=a.id,
        version=next_ver,
        status="published",
        author_id=user_id,
        author_name=author_name or "",
        note=(note or f"发布版本 v{next_ver}").strip()[:240],
        snapshot=_build_version_snapshot(a),
    )
    db.add(ver)
    await db.commit()
    await db.refresh(a)
    await db.refresh(ver)
    kb_map, mcp_map, stats_map, ver_map = await _load_enrichment_maps(db, [a])
    return {
        "agent": serialize_agent(
            a,
            kb_name_map=kb_map,
            mcp_name_map=mcp_map,
            stats=stats_map.get(a.id),
            version_count=ver_map.get(a.id, 1),
        ),
        "version": serialize_agent_version(ver),
    }


async def list_agent_versions(db: AsyncSession, agent_id: str) -> list[dict[str, Any]]:
    await get_agent_row(db, agent_id)
    rows = (
        await db.execute(
            select(AgentVersion)
            .where(AgentVersion.agent_id == agent_id)
            .order_by(AgentVersion.version.desc())
        )
    ).scalars().all()
    return [serialize_agent_version(v) for v in rows]


async def rollback_agent_version(
    db: AsyncSession,
    agent_id: str,
    version: int,
    *,
    user_id: str | None = None,
    author_name: str = "",
) -> dict[str, Any]:
    a = await get_agent_row(db, agent_id)
    target = (
        await db.execute(
            select(AgentVersion).where(
                AgentVersion.agent_id == agent_id, AgentVersion.version == version
            )
        )
    ).scalar_one_or_none()
    if not target:
        raise NotFoundError(f"未找到版本 v{version}", code="AGENT_VERSION_NOT_FOUND")

    _apply_snapshot(a, target.snapshot if isinstance(target.snapshot, dict) else {})
    next_ver = await _next_version_number(db, a)
    now = _utcnow()
    a.status = "active"
    a.current_version = next_ver
    a.published_at = now
    a.updated_at = now
    ver = AgentVersion(
        agent_id=a.id,
        version=next_ver,
        status="published",
        author_id=user_id,
        author_name=author_name or "",
        note=f"回滚至 v{version}",
        snapshot=_build_version_snapshot(a),
    )
    db.add(ver)
    await db.commit()
    await db.refresh(a)
    await db.refresh(ver)
    kb_map, mcp_map, stats_map, ver_map = await _load_enrichment_maps(db, [a])
    return {
        "agent": serialize_agent(
            a,
            kb_name_map=kb_map,
            mcp_name_map=mcp_map,
            stats=stats_map.get(a.id),
            version_count=ver_map.get(a.id, 1),
        ),
        "version": serialize_agent_version(ver),
    }


async def set_agent_status(db: AsyncSession, agent_id: str, status: str) -> dict[str, Any]:
    a = await get_agent_row(db, agent_id)
    target_status = normalize_status(status)
    if target_status not in ("active", "disabled"):
        raise BadRequestError("状态仅支持 active 或 disabled", code="AGENT_INVALID_STATUS")
    if a.is_default and target_status != "active":
        raise BadRequestError(
            "默认智能体不可停用，请先将其他智能体设为默认", code="AGENT_DEFAULT_PROTECTED"
        )
    a.status = target_status
    if target_status == "active" and a.published_at is None:
        a.published_at = _utcnow()
    a.updated_at = _utcnow()
    await db.commit()
    await db.refresh(a)
    kb_map, mcp_map, stats_map, ver_map = await _load_enrichment_maps(db, [a])
    return serialize_agent(
        a,
        kb_name_map=kb_map,
        mcp_name_map=mcp_map,
        stats=stats_map.get(a.id),
        version_count=ver_map.get(a.id, 0),
    )


async def set_default_agent(db: AsyncSession, agent_id: str) -> dict[str, Any]:
    a = await get_agent_row(db, agent_id)
    if a.status != "active":
        raise BadRequestError("仅已发布的智能体可设为默认", code="AGENT_INVALID_DEFAULT")
    if normalize_visibility(a.visibility) != "public":
        raise BadRequestError("仅全员公开的智能体可设为默认", code="AGENT_INVALID_DEFAULT")
    await db.execute(update(AgentProfile).where(AgentProfile.id != a.id).values(is_default=False))
    a.is_default = True
    a.updated_at = _utcnow()
    await db.commit()
    await db.refresh(a)
    kb_map, mcp_map, stats_map, ver_map = await _load_enrichment_maps(db, [a])
    return serialize_agent(
        a,
        kb_name_map=kb_map,
        mcp_name_map=mcp_map,
        stats=stats_map.get(a.id),
        version_count=ver_map.get(a.id, 0),
    )


async def clone_agent_profile(
    db: AsyncSession,
    agent_id: str,
    *,
    user_id: str | None,
    author_name: str = "",
) -> dict[str, Any]:
    orig = await get_agent_row(db, agent_id)
    snap = _build_version_snapshot(orig)
    snap["name"] = f"{orig.name} (副本)"[:120]
    snap["status"] = "draft"
    snap["is_default"] = False
    return await create_agent_profile(db, snap, user_id=user_id, author_name=author_name)


async def export_agent_profile(db: AsyncSession, agent_id: str) -> dict[str, Any]:
    a = await get_agent_row(db, agent_id)
    return {
        "schema_version": "1.0",
        "exported_at": _iso(_utcnow()),
        "agent": _build_version_snapshot(a),
    }


async def import_agent_profile(
    db: AsyncSession,
    payload: dict[str, Any],
    *,
    user_id: str | None,
    author_name: str = "",
) -> dict[str, Any]:
    raw_agent = payload.get("agent") if isinstance(payload.get("agent"), dict) else payload
    if not isinstance(raw_agent, dict) or not str(raw_agent.get("name") or "").strip():
        raise BadRequestError("导入 JSON 缺少有效的 agent.name 字段", code="AGENT_INVALID_IMPORT")

    warnings: list[str] = []
    data = copy.deepcopy(raw_agent)
    raw_kbs = normalize_str_list(data.get("kb_ids"), limit=50, max_len=64)
    if raw_kbs:
        existing_kbs = set(
            (await db.execute(select(KnowledgeBase.id).where(KnowledgeBase.id.in_(raw_kbs))))
            .scalars()
            .all()
        )
        kept_kbs = [k for k in raw_kbs if k in existing_kbs]
        dropped = len(raw_kbs) - len(kept_kbs)
        if dropped > 0:
            warnings.append(f"已忽略 {dropped} 个当前环境不存在的知识库绑定。")
        data["kb_ids"] = kept_kbs

    raw_mcps = normalize_str_list(data.get("mcp_ids"), limit=50, max_len=64)
    if raw_mcps:
        existing_mcps = set(
            (await db.execute(select(McpServer.id).where(McpServer.id.in_(raw_mcps))))
            .scalars()
            .all()
        )
        kept_mcps = [m for m in raw_mcps if m in existing_mcps]
        dropped = len(raw_mcps) - len(kept_mcps)
        if dropped > 0:
            warnings.append(f"已忽略 {dropped} 个当前环境不存在的 MCP 连接器绑定。")
        data["mcp_ids"] = kept_mcps

    # Safety: imported agents always start as draft and non-default
    data["status"] = "draft"
    data["is_default"] = False
    created = await create_agent_profile(db, data, user_id=user_id, author_name=author_name)
    return {"agent": created, "warnings": warnings}


async def delete_agent_profile(db: AsyncSession, agent_id: str) -> dict[str, Any]:
    a = await get_agent_row(db, agent_id)
    if a.is_default:
        raise BadRequestError(
            "默认智能体不可删除，请先将其他智能体设为默认", code="AGENT_DEFAULT_PROTECTED"
        )
    conv_res = await db.execute(
        update(Conversation).where(Conversation.agent_id == a.id).values(agent_id=None)
    )
    folder_res = await db.execute(
        update(ConversationFolder)
        .where(ConversationFolder.default_agent_id == a.id)
        .values(default_agent_id=None)
    )
    await db.delete(a)
    await db.commit()
    return {
        "status": "deleted",
        "detached_conversations": int(conv_res.rowcount or 0),
        "detached_folders": int(folder_res.rowcount or 0),
    }


async def resolve_agent_for_user(
    db: AsyncSession,
    user: dict[str, Any],
    agent_id: str | None = None,
    *,
    fallback_to_default: bool = True,
    allow_draft: bool = False,
) -> AgentProfile | None:
    clean_id = (agent_id or "").strip() or None
    if clean_id:
        agent = (
            await db.execute(select(AgentProfile).where(AgentProfile.id == clean_id))
        ).scalar_one_or_none()
        if agent is not None:
            if allow_draft and _has_manage_permission(user):
                return agent
            if can_user_access_agent(agent, user):
                return agent
            if not fallback_to_default:
                return None
        elif not fallback_to_default:
            return None
    if not fallback_to_default:
        return None
    default_agent = await ensure_default_agent(db)
    return default_agent


def _apply_dict_override(base: dict[str, Any], override: dict[str, Any] | None) -> dict[str, Any]:
    out = dict(base)
    if not override:
        return out
    allowed_fields = {
        "name",
        "model",
        "temperature",
        "max_tokens",
        "max_rounds",
        "retrieval_mode",
        "top_k",
        "vector_weight",
        "rrf_k",
        "score_threshold",
        "use_rerank",
        "rerank_model",
        "system_prompt",
        "strict_citation",
        "kb_ids",
        "mcp_ids",
        "tools",
        "hitl_tools",
    }
    for k, v in override.items():
        if k in allowed_fields and v is not None:
            out[k] = v
    return out


async def resolve_agent_runtime_config(
    db: AsyncSession,
    base_cfg: dict[str, Any],
    agent: AgentProfile | None,
    user: dict[str, Any],
    *,
    requested_kb_ids: list[str] | None = None,
    draft_override: dict[str, Any] | None = None,
    stateless_api: bool = False,
) -> tuple[dict[str, Any], list[str], dict[str, Any]]:
    """Merge SystemConfig + AgentProfile (+ optional Playground draft override) with strict ACL and workspace guards."""
    cfg = dict(base_cfg)
    effective: dict[str, Any] = _build_version_snapshot(agent) if agent is not None else {}
    effective = _apply_dict_override(effective, draft_override)

    if effective:
        model_val = str(effective.get("model") or "").strip()
        if model_val:
            cfg["llm_model"] = model_val
        if effective.get("temperature") is not None:
            cfg["llm_temperature"] = max(0.0, min(2.0, float(effective["temperature"])))
        if effective.get("max_tokens"):
            cfg["llm_max_tokens"] = max(64, min(128000, int(effective["max_tokens"])))
        if effective.get("max_rounds") is not None:
            cfg["max_tool_rounds"] = max(1, min(20, int(effective["max_rounds"])))
        if effective.get("retrieval_mode"):
            cfg["retrieval_mode"] = normalize_retrieval_mode(effective.get("retrieval_mode"))
        if effective.get("top_k") is not None:
            cfg["top_k"] = max(1, min(30, int(effective["top_k"])))
        if effective.get("vector_weight") is not None:
            vw = max(0.0, min(1.0, float(effective["vector_weight"])))
            cfg["rrf_vector_weight"] = vw
            cfg["rrf_keyword_weight"] = round(1.0 - vw, 4)
        if effective.get("rrf_k") is not None:
            cfg["rrf_k"] = max(1, min(200, int(effective["rrf_k"])))
        if effective.get("score_threshold") is not None:
            cfg["score_threshold"] = max(0.0, min(1.0, float(effective["score_threshold"])))
        if effective.get("use_rerank") is not None:
            cfg["use_rerank"] = bool(effective["use_rerank"])
        rerank_model = str(effective.get("rerank_model") or "").strip()
        if rerank_model and str(base_cfg.get("rerank_provider") or "none") != "none":
            cfg["rerank_model"] = rerank_model
        sys_prompt = str(effective.get("system_prompt") or "").strip()
        if sys_prompt:
            cfg["system_prompt"] = sys_prompt
        cfg["strict_citation"] = bool(effective.get("strict_citation", False))

        if "tools" in effective and isinstance(effective["tools"], list):
            cfg["agent_allowed_tools"] = normalize_tool_ids(effective["tools"])
            cfg["agent_tools_strict"] = True
        else:
            cfg["agent_tools_strict"] = False

        cfg["agent_mcp_ids"] = normalize_str_list(effective.get("mcp_ids"), limit=50, max_len=64)
        cfg["agent_hitl_tools"] = normalize_tool_ids(effective.get("hitl_tools") or [])

    if stateless_api:
        cfg["exclude_hitl_tools"] = True
        cfg["enable_hitl"] = False
        cfg["enable_checkpointer"] = False

    # Enforce KB ACL intersection: user can never gain extra KBs via agent profile
    agent_kbs = normalize_str_list(effective.get("kb_ids"), limit=50, max_len=64) if effective else []
    clean_req_kbs = normalize_str_list(requested_kb_ids, limit=50, max_len=64) if requested_kb_ids else []
    target_kbs = clean_req_kbs or agent_kbs or None
    allowed_kb_ids = await retrieval_service.get_allowed_kb_ids(
        db, user, target_kbs, admin_bypass=False
    )

    meta = {
        "agent_id": agent.id if agent is not None else None,
        "agent_name": str(effective.get("name") or (agent.name if agent else "")),
        "agent_version": int(agent.current_version or 0) if agent is not None else 0,
        "model": str(cfg.get("llm_model") or ""),
        "draft_override_applied": bool(draft_override),
    }
    return cfg, allowed_kb_ids, meta
