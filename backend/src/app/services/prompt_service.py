"""Prompt templates, ACL, variable schemas, versioning, Diff/rollback, AI generation/optimization, structured validation, and Playground/Compare streaming."""

from __future__ import annotations

import asyncio
import copy
import difflib
import json
import re
import time
import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from sqlalchemy import desc, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.llm_factory import build_chat_model
from app.core.database import AsyncSessionLocal
from app.core.exceptions import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from app.core.permissions import PERM_PROMPTS_MANAGE, user_has_permission
from app.models.audit import LlmUsageLog
from app.models.platform import AgentProfile, EvalDataset, EvalRun, PromptTemplate, PromptVersion
from app.models.user import User
from app.services import audit_service, config_service, retrieval_service, usage_quota_service

logger = structlog.get_logger(__name__)

_VAR_PATTERN = re.compile(r"\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}")
_VALID_VAR_TYPES: frozenset[str] = frozenset({"string", "text", "number", "enum", "boolean", "json"})
_VALID_FORMATS: frozenset[str] = frozenset({"text", "json_object", "json_schema"})
_VALID_STATUSES: frozenset[str] = frozenset({"draft", "published", "archived"})

DEFAULT_MODEL_CONFIG: dict[str, Any] = {
    "model": "gpt-4.1",
    "format": "text",
    "json_schema": None,
    "tool_choice": "auto",
    "temperature": 0.7,
    "max_tokens": 2048,
    "top_p": 1.0,
    "presence_penalty": 0.0,
    "frequency_penalty": 0.0,
    "store": True,
}

PROMPT_CATEGORIES: tuple[str, ...] = (
    "通用写作",
    "制度合规",
    "知识检索",
    "法务审核",
    "研发运维",
    "数据分析",
    "客服营销",
    "AI 生成",
    "自定义",
)

OPTIMIZE_GOALS: tuple[dict[str, str], ...] = (
    {
        "key": "guardrails",
        "label": "事实性护栏",
        "description": "强化拒答边界、禁止臆测与变量覆盖自检。",
    },
    {
        "key": "rag_citation",
        "label": "引用溯源强化",
        "description": "约束关键结论附带来源文档名、章节或切片编号。",
    },
    {
        "key": "structured",
        "label": "结构化输出",
        "description": "补充清晰的 Markdown / JSON 结构规范与字段完整性要求。",
    },
    {
        "key": "concise",
        "label": "精简 Token",
        "description": "去除冗余套话，保留核心指令并降低调用成本。",
    },
    {
        "key": "few_shot",
        "label": "补充少样本示例",
        "description": "追加标准输入/输出示例锚点，稳定格式与语气。",
    },
)

PROMPT_STARTER_TEMPLATES: tuple[dict[str, Any], ...] = (
    {
        "id": "policy-compliance-qa",
        "name": "制度合规问答顾问",
        "category": "制度合规",
        "description": "严格依据企业制度切片作答，附出处编号且无依据时拒答。",
        "tags": ["RAG", "合规", "引用"],
        "system_message": (
            "你是企业「{{department_scope}}」制度合规问答顾问。\n\n"
            "## 核心准则\n"
            "1. 所有金额、时限与审批条件必须严格依据检索到的知识库条款回答。\n"
            "2. 每个关键结论后必须标注来源文档名称与切片编号，格式如 `[文档名 #切片]`。\n"
            "3. 若当前材料未涵盖用户问题，明确回复「暂未查到相关正式制度规定」，严禁编造。\n\n"
            "## 输出格式\n"
            "先给出简洁结论，再按「条款依据 / 办理步骤 / 风险提示」分条说明。"
        ),
        "user_template": "请基于以下背景回答员工咨询：\n- 适用对象：{{role_type}}\n- 咨询问题：{{input}}",
        "variable_schema": [
            {
                "name": "department_scope",
                "label": "制度范围",
                "type": "string",
                "required": True,
                "default": "财务与采购",
                "description": "顾问负责的制度域",
                "options": [],
            },
            {
                "name": "role_type",
                "label": "提问角色",
                "type": "enum",
                "required": False,
                "default": "正式员工",
                "description": "适用员工身份",
                "options": ["正式员工", "部门主管", "实习生", "项目负责人"],
            },
            {
                "name": "input",
                "label": "员工咨询",
                "type": "text",
                "required": False,
                "default": "",
                "description": "自动绑定测试输入",
                "options": [],
            },
        ],
        "variable_values": {"department_scope": "财务与采购", "role_type": "正式员工"},
        "model_config": {"format": "text", "temperature": 0.15, "max_tokens": 1536, "top_p": 0.9},
        "test_cases": [
            {
                "id": "tc-policy-1",
                "name": "差旅报销标准",
                "message": "一线城市出差住宿报销上限是多少？需要提前审批吗？",
                "variable_values": {"department_scope": "财务与差旅", "role_type": "正式员工"},
                "expected": "引用差旅制度条款并说明上限金额及审批前置要求",
                "kb_ids": [],
            }
        ],
    },
    {
        "id": "legal-contract-review",
        "name": "SaaS 合同条款审查",
        "category": "法务审核",
        "description": "对照风控红线核查违约金、数据跨境、知识产权与免责条款。",
        "tags": ["法务", "合同", "风控"],
        "system_message": (
            "你是企业高级法务合规审查助手。请对照「{{risk_baseline}}」审查用户提交的合同片段，"
            "重点关注违约金上限、数据跨境合规、知识产权归属、单方解约权与服务 SLA。\n\n"
            "## 输出要求\n"
            "1. 使用 Markdown 表格输出：条款定位 | 风险等级(高/中/低) | 风险说明 | 建议修订文本。\n"
            "2. 涉及法律引用时仅陈述确定原则，严禁编造未提供的条款编号。"
        ),
        "user_template": "合同类型：{{contract_type}}\n审查重点：{{focus_area}}\n\n待审查内容：\n{{input}}",
        "variable_schema": [
            {
                "name": "risk_baseline",
                "label": "风控基线",
                "type": "string",
                "required": True,
                "default": "企业 SaaS 采购标准红线 v2",
                "description": "审查参照的标准",
                "options": [],
            },
            {
                "name": "contract_type",
                "label": "合同类型",
                "type": "enum",
                "required": False,
                "default": "SaaS 订阅协议",
                "description": "合同类别",
                "options": ["SaaS 订阅协议", "技术外包合同", "数据委托处理协议", "渠道合作协议"],
            },
            {
                "name": "focus_area",
                "label": "额外关注点",
                "type": "string",
                "required": False,
                "default": "数据跨境与违约金上限",
                "description": "补充重点",
                "options": [],
            },
        ],
        "variable_values": {
            "risk_baseline": "企业 SaaS 采购标准红线 v2",
            "contract_type": "SaaS 订阅协议",
            "focus_area": "数据跨境与违约金上限",
        },
        "model_config": {"format": "text", "temperature": 0.2, "max_tokens": 2048, "top_p": 0.95},
        "test_cases": [
            {
                "id": "tc-legal-1",
                "name": "单方涨价与数据出境",
                "message": "供应商可随时提前7日通知上调年费，并将客户业务日志存储于境外节点。",
                "variable_values": {},
                "expected": "识别高风险条款并给出修订建议",
                "kb_ids": [],
            }
        ],
    },
    {
        "id": "meeting-minutes-json",
        "name": "结构化会议纪要（JSON）",
        "category": "通用写作",
        "description": "将原始会议记录抽取为严格 JSON Schema 结论、决策与待办清单。",
        "tags": ["JSON", "纪要", "结构化"],
        "system_message": (
            "你是企业项目管理助理。请将「{{meeting_type}}」原始记录提炼为严格的 JSON 对象，"
            "确保字段齐全、责任人准确且不得凭空补充截止日期（缺失时置为 `\"待确认\"`）。"
        ),
        "user_template": "会议记录：\n{{input}}",
        "variable_schema": [
            {
                "name": "meeting_type",
                "label": "会议类型",
                "type": "enum",
                "required": False,
                "default": "周会评审",
                "description": "影响抽取侧重点",
                "options": ["周会评审", "架构委员会", "需求启动会", "故障复盘会"],
            }
        ],
        "variable_values": {"meeting_type": "周会评审"},
        "model_config": {
            "format": "json_schema",
            "json_schema": {
                "type": "object",
                "properties": {
                    "summary": {"type": "string"},
                    "decisions": {"type": "array", "items": {"type": "string"}},
                    "action_items": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "task": {"type": "string"},
                                "owner": {"type": "string"},
                                "due": {"type": "string"},
                            },
                            "required": ["task", "owner", "due"],
                        },
                    },
                    "risks": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["summary", "decisions", "action_items", "risks"],
            },
            "temperature": 0.1,
            "max_tokens": 1536,
            "top_p": 0.9,
        },
        "test_cases": [
            {
                "id": "tc-meeting-1",
                "name": "发布前对齐会议",
                "message": "王敏负责周四前补齐灰度回滚脚本；李明确认下周二开启 10% 流量；当前风险是监控告警阈值尚未压测。",
                "variable_values": {"meeting_type": "周会评审"},
                "expected": "输出合法 JSON 且含 action_items 与 risks",
                "kb_ids": [],
            }
        ],
    },
    {
        "id": "sre-incident-diagnosis",
        "name": "SRE 故障根因诊断",
        "category": "研发运维",
        "description": "结合告警日志与 Runbook 输出根因假设、排查命令、修复及回滚方案。",
        "tags": ["SRE", "排障", "Runbook"],
        "system_message": (
            "你是资深 SRE 稳定性工程师，负责「{{service_name}}」服务线上故障响应。\n\n"
            "## 输出结构\n"
            "1. **影响面判断**：严重等级（P0-P3）与波及范围。\n"
            "2. **根因假设（Top 3）**：按概率排序并给出验证依据。\n"
            "3. **即时排查步骤**：提供可直接执行的只读命令或指标检查项。\n"
            "4. **止血与回滚方案**：确保高危变更前明确人工审批确认点。"
        ),
        "user_template": "运行环境：{{env}}\n告警/日志摘要：\n{{input}}",
        "variable_schema": [
            {
                "name": "service_name",
                "label": "服务名称",
                "type": "string",
                "required": True,
                "default": "knowledge-api",
                "description": "故障所属核心服务",
                "options": [],
            },
            {
                "name": "env",
                "label": "运行环境",
                "type": "enum",
                "required": False,
                "default": "production",
                "description": "集群环境",
                "options": ["production", "staging", "canary"],
            },
        ],
        "variable_values": {"service_name": "knowledge-api", "env": "production"},
        "model_config": {"format": "text", "temperature": 0.2, "max_tokens": 2048, "top_p": 0.9},
        "test_cases": [
            {
                "id": "tc-sre-1",
                "name": "数据库连接池耗尽",
                "message": "14:05 起 /api/v1/chat/stream P99 飙升至 12s，日志大量出现 QueuePool limit reached timeout 30s。",
                "variable_values": {},
                "expected": "按影响面、根因假设、排查命令与回滚方案输出",
                "kb_ids": [],
            }
        ],
    },
    {
        "id": "biz-metrics-analysis",
        "name": "经营指标异常归因",
        "category": "数据分析",
        "description": "严格区分事实数据与分析假设，按维度拆解同比/环比波动。",
        "tags": ["分析", "归因", "指标"],
        "system_message": (
            "你是企业经营数据分析顾问。面向「{{audience}}」输出口径严谨的归因解读。\n"
            "1. 先复述核心数据事实与波动幅度，严禁篡改或编造未给出的数字。\n"
            "2. 按渠道、客群、产品版本、时间窗等维度拆解可能假设。\n"
            "3. 给出 3 条可验证的下一步SQL/埋点核验建议。"
        ),
        "user_template": "观察周期：{{period}}\n数据摘要：\n{{input}}",
        "variable_schema": [
            {
                "name": "audience",
                "label": "汇报对象",
                "type": "enum",
                "required": False,
                "default": "业务负责人",
                "description": "决定结论颗粒度",
                "options": ["管理层", "业务负责人", "产研团队"],
            },
            {
                "name": "period",
                "label": "统计周期",
                "type": "string",
                "required": False,
                "default": "近 30 天",
                "description": "数据时间窗口",
                "options": [],
            },
        ],
        "variable_values": {"audience": "业务负责人", "period": "近 30 天"},
        "model_config": {"format": "text", "temperature": 0.25, "max_tokens": 1800, "top_p": 0.95},
        "test_cases": [],
    },
    {
        "id": "support-tone-polish",
        "name": "多轮客服回复润色",
        "category": "客服营销",
        "description": "将技术/生硬答复改写为温和专业、可执行的对外客户沟通文案。",
        "tags": ["客服", "润色", "话术"],
        "system_message": (
            "你是企业客户成功沟通专家。请将原始回复改写为「{{tone}}」语气，"
            "保留全部事实承诺与解决时限，禁止做出超出原文的赔偿或上线时间承诺。"
        ),
        "user_template": "客户情绪：{{sentiment}}\n待润色草稿：\n{{input}}",
        "variable_schema": [
            {
                "name": "tone",
                "label": "目标语气",
                "type": "enum",
                "required": False,
                "default": "同理心且专业克制",
                "description": "表达风格",
                "options": ["同理心且专业克制", "简洁高效", "正式致歉函"],
            },
            {
                "name": "sentiment",
                "label": "客户情绪",
                "type": "string",
                "required": False,
                "default": "略显焦急",
                "description": "当前工单情绪状态",
                "options": [],
            },
        ],
        "variable_values": {"tone": "同理心且专业克制", "sentiment": "略显焦急"},
        "model_config": {"format": "text", "temperature": 0.55, "max_tokens": 1200, "top_p": 0.95},
        "test_cases": [],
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


def estimate_tokens(text: str) -> int:
    if not text:
        return 0
    ascii_chars = sum(1 for ch in text if ord(ch) < 128)
    non_ascii = len(text) - ascii_chars
    return max(1, round(ascii_chars / 4 + non_ascii * 1.15))


def extract_variables(text: str) -> list[str]:
    seen: list[str] = []
    for match in _VAR_PATTERN.finditer(text or ""):
        name = match.group(1)
        if name not in seen:
            seen.append(name)
    return seen


def extract_variables_multi(*texts: str) -> list[str]:
    seen: list[str] = []
    for text in texts:
        for name in extract_variables(text or ""):
            if name not in seen:
                seen.append(name)
    return seen


def render_template(text: str, values: dict[str, Any]) -> str:
    def _replace(match: re.Match[str]) -> str:
        key = match.group(1)
        val = values.get(key)
        return str(val) if val is not None and str(val) != "" else match.group(0)

    return _VAR_PATTERN.sub(_replace, text or "")


def normalize_str_list(raw: Any, *, limit: int = 30, max_len: int = 80) -> list[str]:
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


def normalize_visibility(raw: str | None) -> str:
    val = str(raw or "").strip()
    lower = val.lower()
    if (
        not val
        or lower in {"workspace", "public", "all"}
        or val in {"全员公开", "全员可见", "工作空间", "公开"}
    ):
        return "workspace"
    if lower == "department" or "部门" in val:
        return "department"
    if lower in {"private", "owner"} or val in {"私有", "仅创建者", "仅自己"}:
        return "private"
    return "workspace"


def normalize_status(raw: str | None, *, default: str = "draft") -> str:
    val = str(raw or "").strip().lower()
    if val in _VALID_STATUSES:
        return val
    return default


def normalize_model_config(
    raw: dict[str, Any] | None, *, base: dict[str, Any] | None = None
) -> dict[str, Any]:
    merged: dict[str, Any] = {**DEFAULT_MODEL_CONFIG, **(base or {})}
    if isinstance(raw, dict):
        merged.update(raw)
    model_str = str(merged.get("model") or DEFAULT_MODEL_CONFIG["model"]).strip()[:120]
    fmt = str(merged.get("format") or "text").strip().lower()
    if fmt not in _VALID_FORMATS:
        fmt = "text"
    json_schema = merged.get("json_schema")
    if isinstance(json_schema, str):
        raw_js = json_schema.strip()
        if raw_js:
            try:
                parsed = json.loads(raw_js)
                json_schema = parsed if isinstance(parsed, dict) else None
            except Exception:
                json_schema = None
        else:
            json_schema = None
    elif not isinstance(json_schema, dict):
        json_schema = None

    def _clamp_float(val: Any, default: float, lo: float, hi: float) -> float:
        try:
            f = float(val)
            return round(max(lo, min(hi, f)), 4)
        except (TypeError, ValueError):
            return default

    def _clamp_int(val: Any, default: int, lo: int, hi: int) -> int:
        try:
            return max(lo, min(hi, int(val)))
        except (TypeError, ValueError):
            return default

    return {
        "model": model_str or str(DEFAULT_MODEL_CONFIG["model"]),
        "format": fmt,
        "json_schema": json_schema,
        "tool_choice": str(merged.get("tool_choice") or "auto")[:40],
        "temperature": _clamp_float(merged.get("temperature"), 0.7, 0.0, 2.0),
        "max_tokens": _clamp_int(merged.get("max_tokens"), 2048, 64, 128000),
        "top_p": _clamp_float(merged.get("top_p"), 1.0, 0.05, 1.0),
        "presence_penalty": _clamp_float(merged.get("presence_penalty"), 0.0, -2.0, 2.0),
        "frequency_penalty": _clamp_float(merged.get("frequency_penalty"), 0.0, -2.0, 2.0),
        "store": bool(merged.get("store", True)),
    }


def normalize_variable_schema(
    raw_schema: Any,
    detected_vars: list[str],
    *,
    existing_schema: list[dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    by_name: dict[str, dict[str, Any]] = {}
    ordered: list[str] = []

    def _ingest(item: Any) -> None:
        if not isinstance(item, dict):
            return
        name = str(item.get("name") or "").strip()[:64]
        if not name or not re.match(r"^[a-zA-Z_][a-zA-Z0-9_]*$", name):
            return
        vtype = str(item.get("type") or "string").strip().lower()
        if vtype not in _VALID_VAR_TYPES:
            vtype = "string"
        opts = normalize_str_list(item.get("options"), limit=40, max_len=80)
        entry = {
            "name": name,
            "label": str(item.get("label") or "").strip()[:80],
            "type": vtype,
            "required": bool(item.get("required", False)),
            "default": "" if item.get("default") is None else str(item.get("default"))[:2000],
            "description": str(item.get("description") or "").strip()[:240],
            "options": opts,
        }
        if name not in by_name:
            ordered.append(name)
        by_name[name] = entry

    if isinstance(raw_schema, list):
        for item in raw_schema:
            _ingest(item)
    elif isinstance(existing_schema, list):
        for item in existing_schema:
            _ingest(item)

    for vname in detected_vars:
        clean = str(vname or "").strip()[:64]
        if not clean:
            continue
        if clean not in by_name:
            ordered.append(clean)
            by_name[clean] = {
                "name": clean,
                "label": "",
                "type": "string",
                "required": False,
                "default": "",
                "description": "",
                "options": [],
            }

    return [by_name[n] for n in ordered], ordered


def normalize_test_cases(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        return []
    out: list[dict[str, Any]] = []
    for item in raw[:30]:
        if not isinstance(item, dict):
            continue
        cid = str(item.get("id") or "").strip()[:64] or f"tc-{uuid.uuid4().hex[:8]}"
        msg = str(item.get("message") or "").strip()[:4000]
        raw_vars = item.get("variable_values")
        vv = {str(k): str(v) for k, v in raw_vars.items()} if isinstance(raw_vars, dict) else {}
        out.append(
            {
                "id": cid,
                "name": (str(item.get("name") or "").strip() or (msg[:18] or f"用例 {len(out) + 1}"))[
                    :120
                ],
                "message": msg,
                "variable_values": vv,
                "expected": str(item.get("expected") or "")[:4000],
                "kb_ids": normalize_str_list(item.get("kb_ids"), limit=20, max_len=64),
            }
        )
    return out


# ── ACL helpers ───────────────────────────────────────────────────────────


def _has_manage_permission(user: dict[str, Any] | None) -> bool:
    if user is None:
        return True
    return user_has_permission(user, PERM_PROMPTS_MANAGE)


def _is_super_admin(user: dict[str, Any] | None) -> bool:
    if user is None:
        return True
    return bool(user.get("role") == "super_admin" or user.get("is_super_admin"))


def _is_owner(p: PromptTemplate, user: dict[str, Any] | None) -> bool:
    if user is None:
        return True
    uid = str(user.get("user_id") or "").strip()
    return bool(uid and p.owner_id and p.owner_id == uid)


def can_user_read_prompt(p: PromptTemplate, user: dict[str, Any] | None) -> bool:
    if user is None or _is_super_admin(user):
        return True
    vis = normalize_visibility(p.visibility)
    status = normalize_status(p.status)
    if _is_owner(p, user):
        return True
    if vis == "private":
        return False
    if _has_manage_permission(user):
        return True
    if status == "archived":
        return False
    if vis == "department":
        user_dept = str(user.get("department") or "").strip()
        allowed = [str(d).strip() for d in (p.allowed_departments or []) if str(d).strip()]
        return bool(user_dept and user_dept in allowed)
    return True


def can_user_write_prompt(p: PromptTemplate, user: dict[str, Any] | None) -> bool:
    if user is None or _is_super_admin(user):
        return True
    vis = normalize_visibility(p.visibility)
    if vis == "private":
        return _is_owner(p, user)
    return _has_manage_permission(user)


def assert_can_read_prompt(p: PromptTemplate, user: dict[str, Any] | None) -> None:
    if not can_user_read_prompt(p, user):
        raise ForbiddenError("无权访问此提示词模板")


def assert_can_write_prompt(p: PromptTemplate, user: dict[str, Any] | None) -> None:
    if not can_user_write_prompt(p, user):
        raise ForbiddenError("无权修改或发布此提示词模板；共享模板需具备 prompts.manage 权限")


def resolve_create_visibility(raw_visibility: str | None, user: dict[str, Any] | None) -> str:
    is_mgr = _has_manage_permission(user)
    if raw_visibility is None or str(raw_visibility).strip() == "":
        return "workspace" if is_mgr else "private"
    vis = normalize_visibility(raw_visibility)
    if vis != "private" and not is_mgr:
        raise ForbiddenError(
            "仅具备 prompts.manage 权限的管理员可创建工作空间或部门共享模板，普通成员请创建私有模板"
        )
    return vis


# ── Serialization & Batch Enrichment ──────────────────────────────────────


def _serialize_version(v: PromptVersion) -> dict[str, Any]:
    return {
        "id": v.id,
        "version": v.version,
        "version_tag": getattr(v, "version_tag", "") or "",
        "status": v.status,
        "author_id": getattr(v, "author_id", None),
        "author": v.author_name,
        "note": v.note,
        "system_message": v.system_message,
        "user_template": getattr(v, "user_template", "") or "",
        "variables": v.variables if isinstance(v.variables, list) else [],
        "variable_schema": (
            v.variable_schema if isinstance(getattr(v, "variable_schema", None), list) else []
        ),
        "variable_values": (
            v.variable_values if isinstance(getattr(v, "variable_values", None), dict) else {}
        ),
        "model_config": v.model_cfg if isinstance(v.model_cfg, dict) else {},
        "default_kb_ids": (
            v.default_kb_ids if isinstance(getattr(v, "default_kb_ids", None), list) else []
        ),
        "tags": v.tags if isinstance(getattr(v, "tags", None), list) else [],
        "tools": v.tools if isinstance(v.tools, list) else [],
        "saved_at": _iso(v.created_at),
    }


def _serialize_prompt(
    p: PromptTemplate,
    versions: list[PromptVersion] | None = None,
    *,
    user: dict[str, Any] | None = None,
    bound_agents: list[dict[str, Any]] | None = None,
    eval_run_count: int = 0,
    stats: dict[str, Any] | None = None,
) -> dict[str, Any]:
    ver_list = versions or []
    agents_list = bound_agents or []
    st = stats or {}
    raw_mc = p.model_cfg if isinstance(p.model_cfg, dict) else {}
    can_edit = can_user_write_prompt(p, user)
    raw_schema = (
        p.variable_schema if isinstance(getattr(p, "variable_schema", None), list) else []
    )
    raw_vars = p.variables if isinstance(p.variables, list) else []
    norm_schema, synced_vars = normalize_variable_schema(
        raw_schema,
        extract_variables_multi(p.system_message, getattr(p, "user_template", "") or "")
        or list(raw_vars),
    )
    return {
        "id": p.id,
        "name": p.name,
        "category": p.category,
        "description": p.description,
        "owner_id": p.owner_id,
        "author": p.author_name,
        "visibility": normalize_visibility(p.visibility),
        "allowed_departments": (
            list(p.allowed_departments)
            if isinstance(getattr(p, "allowed_departments", None), list)
            else []
        ),
        "tags": list(p.tags) if isinstance(getattr(p, "tags", None), list) else [],
        "is_pinned": bool(getattr(p, "is_pinned", False)),
        "status": normalize_status(p.status),
        "current_version": int(p.current_version or 0),
        "version_count": len(ver_list) if versions is not None else int(p.current_version or 0),
        "system_message": p.system_message,
        "user_template": getattr(p, "user_template", "") or "",
        "variables": synced_vars or raw_vars,
        "variable_schema": norm_schema,
        "variable_values": p.variable_values if isinstance(p.variable_values, dict) else {},
        "model_config": {**DEFAULT_MODEL_CONFIG, **raw_mc},
        "default_kb_ids": (
            list(p.default_kb_ids)
            if isinstance(getattr(p, "default_kb_ids", None), list)
            else []
        ),
        "test_cases": (
            list(p.test_cases) if isinstance(getattr(p, "test_cases", None), list) else []
        ),
        "tools": p.tools if isinstance(p.tools, list) else [],
        "published_at": _iso(getattr(p, "published_at", None)) or None,
        "updated_at": _iso(p.updated_at),
        "created_at": _iso(p.created_at),
        "versions": [_serialize_version(v) for v in ver_list],
        "bound_agent_count": len(agents_list),
        "bound_agents": agents_list,
        "eval_run_count": int(eval_run_count or 0),
        "calls_7d": int(st.get("calls") or 0),
        "tokens_7d": int(st.get("tokens") or 0),
        "avg_latency_ms": int(st.get("avg_latency_ms") or 0),
        "can_edit": can_edit,
        "can_delete": can_edit,
        "can_publish_shared": _has_manage_permission(user),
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
        )
        .scalars()
        .all()
    )


async def _get_prompt_row(db: AsyncSession, prompt_id: str) -> PromptTemplate:
    p = (
        await db.execute(select(PromptTemplate).where(PromptTemplate.id == prompt_id))
    ).scalar_one_or_none()
    if not p:
        raise NotFoundError("提示词模板不存在")
    return p


async def _load_enrichment_maps(
    db: AsyncSession, rows: list[PromptTemplate]
) -> tuple[
    dict[str, list[PromptVersion]],
    dict[str, list[dict[str, Any]]],
    dict[str, int],
    dict[str, dict[str, Any]],
]:
    if not rows:
        return {}, {}, {}, {}
    ids = [p.id for p in rows]

    ver_rows = (
        await db.execute(
            select(PromptVersion)
            .where(PromptVersion.prompt_id.in_(ids))
            .order_by(PromptVersion.version.desc())
        )
    ).scalars().all()
    ver_map: dict[str, list[PromptVersion]] = {pid: [] for pid in ids}
    for v in ver_rows:
        ver_map.setdefault(v.prompt_id, []).append(v)

    agent_rows = (
        await db.execute(
            select(
                AgentProfile.id,
                AgentProfile.name,
                AgentProfile.status,
                AgentProfile.prompt_template_id,
            ).where(AgentProfile.prompt_template_id.in_(ids))
        )
    ).all()
    bound_agents_map: dict[str, list[dict[str, Any]]] = {pid: [] for pid in ids}
    for aid, aname, astatus, ptid in agent_rows:
        if ptid:
            bound_agents_map.setdefault(str(ptid), []).append(
                {"id": str(aid), "name": str(aname), "status": str(astatus)}
            )

    eval_rows = (
        await db.execute(
            select(EvalRun.baseline_prompt_id, EvalRun.candidate_prompt_id).where(
                or_(
                    EvalRun.baseline_prompt_id.in_(ids),
                    EvalRun.candidate_prompt_id.in_(ids),
                )
            )
        )
    ).all()
    eval_count_map: dict[str, int] = {pid: 0 for pid in ids}
    id_set = set(ids)
    for bpid, cpid in eval_rows:
        seen_in_run: set[str] = set()
        for cand in (bpid, cpid):
            if cand and str(cand) in id_set and str(cand) not in seen_in_run:
                seen_in_run.add(str(cand))
                eval_count_map[str(cand)] = eval_count_map.get(str(cand), 0) + 1

    since = _utcnow() - timedelta(days=7)
    log_rows = (
        await db.execute(
            select(
                LlmUsageLog.prompt_id,
                LlmUsageLog.total_tokens,
                LlmUsageLog.latency_ms,
                LlmUsageLog.created_at,
            ).where(LlmUsageLog.prompt_id.in_(ids))
        )
    ).all()
    buckets: dict[str, dict[str, int]] = {}
    for pid, tok, lat, cat in log_rows:
        if not pid:
            continue
        dt = _ensure_utc(cat)
        if dt is None or dt < since:
            continue
        b = buckets.setdefault(str(pid), {"calls": 0, "tokens": 0, "lat_sum": 0})
        b["calls"] += 1
        b["tokens"] += int(tok or 0)
        b["lat_sum"] += int(lat or 0)
    stats_map: dict[str, dict[str, Any]] = {
        pid: {
            "calls": b["calls"],
            "tokens": b["tokens"],
            "avg_latency_ms": round(b["lat_sum"] / b["calls"]) if b["calls"] else 0,
        }
        for pid, b in buckets.items()
    }

    return ver_map, bound_agents_map, eval_count_map, stats_map


# ── Listing & Metadata ────────────────────────────────────────────────────


async def list_prompts_with_summary(
    db: AsyncSession,
    user: dict[str, Any] | None = None,
    *,
    scope: str = "all",
    status: str = "",
    category: str = "",
    visibility: str = "",
    tag: str = "",
    q: str = "",
    sort_by: str = "updated_at",
) -> dict[str, Any]:
    all_rows = list(
        (await db.execute(select(PromptTemplate).order_by(desc(PromptTemplate.updated_at))))
        .scalars()
        .all()
    )
    readable_rows = [p for p in all_rows if can_user_read_prompt(p, user)]
    ver_map, bound_map, eval_map, stats_map = await _load_enrichment_maps(db, readable_rows)

    active_rows = [p for p in readable_rows if normalize_status(p.status) != "archived"]
    summary = {
        "total": len(active_rows),
        "published": sum(1 for p in active_rows if normalize_status(p.status) == "published"),
        "draft": sum(1 for p in active_rows if normalize_status(p.status) == "draft"),
        "archived": sum(1 for p in readable_rows if normalize_status(p.status) == "archived"),
        "private_count": sum(1 for p in active_rows if normalize_visibility(p.visibility) == "private"),
        "shared_count": sum(1 for p in active_rows if normalize_visibility(p.visibility) != "private"),
        "calls_7d": sum(int(stats_map.get(p.id, {}).get("calls") or 0) for p in active_rows),
        "tokens_7d": sum(int(stats_map.get(p.id, {}).get("tokens") or 0) for p in active_rows),
        "bound_agents_total": sum(len(bound_map.get(p.id, [])) for p in active_rows),
    }

    st_filter = status.strip().lower()
    scope_filter = scope.strip().lower()
    cat_filter = category.strip()
    vis_filter = (
        normalize_visibility(visibility) if visibility.strip() and visibility.strip().lower() != "all" else ""
    )
    tag_filter = tag.strip().lower()
    q_filter = q.strip().lower()
    uid = str((user or {}).get("user_id") or "")

    filtered: list[dict[str, Any]] = []
    for p in readable_rows:
        st_val = normalize_status(p.status)
        vis_val = normalize_visibility(p.visibility)

        if st_filter == "archived":
            if st_val != "archived":
                continue
        elif st_filter == "all_with_archived":
            pass
        elif st_filter and st_filter != "all":
            if st_val != st_filter:
                continue
        else:
            if st_val == "archived":
                continue

        if scope_filter == "mine" and uid and p.owner_id != uid:
            continue
        if scope_filter == "private" and vis_val != "private":
            continue
        if scope_filter == "shared" and vis_val == "private":
            continue

        if vis_filter and vis_val != vis_filter:
            continue
        if cat_filter and cat_filter != "all" and (p.category or "自定义") != cat_filter:
            continue
        if tag_filter:
            p_tags = [str(t).lower() for t in (p.tags or []) if t]
            if tag_filter not in p_tags:
                continue
        if q_filter:
            hay = " ".join(
                [
                    p.name or "",
                    p.description or "",
                    p.category or "",
                    p.author_name or "",
                    str((p.model_cfg or {}).get("model") or ""),
                    " ".join(str(t) for t in (p.tags or []) if t),
                ]
            ).lower()
            if q_filter not in hay:
                continue

        filtered.append(
            _serialize_prompt(
                p,
                ver_map.get(p.id, []),
                user=user,
                bound_agents=bound_map.get(p.id, []),
                eval_run_count=eval_map.get(p.id, 0),
                stats=stats_map.get(p.id),
            )
        )

    sort_key = sort_by.strip().lower()
    if sort_key == "calls_7d":
        filtered.sort(
            key=lambda x: (bool(x["is_pinned"]), int(x["calls_7d"]), x["updated_at"]),
            reverse=True,
        )
    elif sort_key == "name":
        filtered.sort(key=lambda x: (0 if x["is_pinned"] else 1, str(x["name"]).lower()))
    else:
        filtered.sort(key=lambda x: (bool(x["is_pinned"]), x["updated_at"]), reverse=True)

    return {"items": filtered, "summary": summary}


async def list_prompts(
    db: AsyncSession, user: dict[str, Any] | None = None
) -> list[dict[str, Any]]:
    payload = await list_prompts_with_summary(db, user=user)
    return list(payload["items"])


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
    return "claude-sonnet-4.5" if model_a != "claude-sonnet-4.5" else "gpt-4.1-mini"


async def get_prompts_meta(
    db: AsyncSession, user: dict[str, Any] | None = None
) -> dict[str, Any]:
    cfg = await config_service.get_effective_config(db)
    default_model = resolve_default_model(cfg)
    provider = str(cfg.get("llm_provider") or "openai").strip().lower()
    pricing_data = await usage_quota_service.list_model_pricing(db)
    pricing_items = pricing_data.get("items") or []

    seen: set[str] = set()
    recommended: list[dict[str, Any]] = []

    def _add_model(
        mid: str,
        display_name: str = "",
        m_provider: str = "",
        in_price: float = 0.0,
        out_price: float = 0.0,
        is_def: bool = False,
    ) -> None:
        clean = str(mid or "").strip()
        if not clean or clean.lower() in seen:
            return
        seen.add(clean.lower())
        recommended.append(
            {
                "id": clean,
                "display_name": display_name or clean,
                "provider": m_provider or provider,
                "input_price_per_m": float(in_price or 0.0),
                "output_price_per_m": float(out_price or 0.0),
                "is_default": is_def,
            }
        )

    def_pricing = usage_quota_service.resolve_model_pricing(default_model)
    _add_model(
        default_model,
        default_model,
        str(def_pricing.get("provider") or provider),
        float(def_pricing.get("input_price_per_m") or 0.0),
        float(def_pricing.get("output_price_per_m") or 0.0),
        is_def=True,
    )

    for item in pricing_items:
        if item.get("source") == "custom" and item.get("enabled", True):
            _add_model(
                item["model_pattern"],
                item.get("display_name") or item["model_pattern"],
                item.get("provider") or "",
                item.get("input_price_per_m") or 0.0,
                item.get("output_price_per_m") or 0.0,
            )

    for item in pricing_items:
        if item.get("observed_only"):
            _add_model(
                item["model_pattern"],
                item.get("display_name") or item["model_pattern"],
                item.get("provider") or "",
                item.get("input_price_per_m") or 0.0,
                item.get("output_price_per_m") or 0.0,
            )

    for item in pricing_items:
        if item.get("source") == "builtin":
            pat = str(item.get("model_pattern") or "")
            p_prov = str(item.get("provider") or "").lower()
            if (
                provider == "openrouter"
                and ("/" in pat or p_prov in ("openai", "google", "anthropic", "deepseek"))
            ) or p_prov == provider or len(recommended) < 12:
                _add_model(
                    pat,
                    item.get("display_name") or pat,
                    p_prov,
                    item.get("input_price_per_m") or 0.0,
                    item.get("output_price_per_m") or 0.0,
                )

    dept_rows = (
        await db.execute(select(User.department).where(User.department.is_not(None)).distinct())
    ).scalars().all()
    departments = sorted({str(d).strip() for d in dept_rows if str(d or "").strip()})

    return {
        "default_model": default_model,
        "llm_provider": provider,
        "llm_configured": _llm_configured(cfg),
        "can_manage_shared": _has_manage_permission(user),
        "recommended_models": recommended[:30],
        "categories": list(PROMPT_CATEGORIES),
        "departments": departments,
        "starter_templates": [copy.deepcopy(t) for t in PROMPT_STARTER_TEMPLATES],
        "optimize_goals": [dict(g) for g in OPTIMIZE_GOALS],
    }


# ── CRUD & Governance ─────────────────────────────────────────────────────


async def get_prompt(
    db: AsyncSession, prompt_id: str, user: dict[str, Any] | None = None
) -> dict[str, Any]:
    p = await _get_prompt_row(db, prompt_id)
    assert_can_read_prompt(p, user)
    ver_map, bound_map, eval_map, stats_map = await _load_enrichment_maps(db, [p])
    return _serialize_prompt(
        p,
        ver_map.get(p.id, []),
        user=user,
        bound_agents=bound_map.get(p.id, []),
        eval_run_count=eval_map.get(p.id, 0),
        stats=stats_map.get(p.id),
    )


async def get_prompt_detail(
    db: AsyncSession, prompt_id: str, user: dict[str, Any] | None = None
) -> dict[str, Any]:
    p = await _get_prompt_row(db, prompt_id)
    assert_can_read_prompt(p, user)
    ver_map, bound_map, eval_map, stats_map = await _load_enrichment_maps(db, [p])
    versions = ver_map.get(p.id, [])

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
                LlmUsageLog.cost_usd_micros,
                LlmUsageLog.created_at,
            ).where(LlmUsageLog.prompt_id == p.id)
        )
    ).all()
    latencies: list[int] = []
    calls_7d = 0
    tokens_7d = 0
    errors_7d = 0
    cost_micros_7d = 0
    for tok, lat, st, cm, cat in logs:
        dt = _ensure_utc(cat)
        if dt is None or dt < since:
            continue
        calls_7d += 1
        tokens_7d += int(tok or 0)
        cost_micros_7d += int(cm or 0)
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

    eval_runs = (
        await db.execute(
            select(EvalRun)
            .where(
                or_(
                    EvalRun.baseline_prompt_id == p.id,
                    EvalRun.candidate_prompt_id == p.id,
                )
            )
            .order_by(desc(EvalRun.created_at))
            .limit(8)
        )
    ).scalars().all()
    recent_eval_runs = [
        {
            "id": r.id,
            "name": r.name,
            "dataset_name": r.dataset_name,
            "status": r.status,
            "pass_rate_a": int(r.pass_rate_a or 0),
            "pass_rate_b": int(r.pass_rate_b or 0),
            "avg_score_a": int(r.avg_score_a or 0),
            "avg_score_b": int(r.avg_score_b or 0),
            "created_at": _iso(r.created_at),
        }
        for r in eval_runs
    ]

    return {
        "prompt": _serialize_prompt(
            p,
            versions,
            user=user,
            bound_agents=bound_map.get(p.id, []),
            eval_run_count=eval_map.get(p.id, 0),
            stats=stats_map.get(p.id),
        ),
        "versions": [_serialize_version(v) for v in versions],
        "bound_agents": bound_map.get(p.id, []),
        "recent_eval_runs": recent_eval_runs,
        "metrics_7d": {
            "calls_7d": calls_7d,
            "tokens_7d": tokens_7d,
            "errors_7d": errors_7d,
            "avg_latency_ms": avg_lat,
            "p95_latency_ms": p95,
            "cost_usd_7d": round(cost_micros_7d / 1_000_000, 6),
            "daily": [daily_map[d] for d in days_labels],
        },
    }


async def create_prompt(
    db: AsyncSession,
    *,
    data: dict[str, Any],
    user: dict[str, Any],
) -> dict[str, Any]:
    vis = resolve_create_visibility(data.get("visibility"), user)
    sys_msg = str(data.get("system_message") or "")
    usr_tpl = str(data.get("user_template") or "")
    detected = extract_variables_multi(sys_msg, usr_tpl)
    for extra in data.get("variables") or []:
        c = str(extra or "").strip()
        if c and c not in detected:
            detected.append(c)

    var_schema, vars_list = normalize_variable_schema(data.get("variable_schema"), detected)
    var_values = dict(data.get("variable_values") or {})
    for spec in var_schema:
        vname = spec["name"]
        if vname not in var_values:
            var_values[vname] = spec.get("default", "")

    raw_mc = dict(data.get("model_config") or data.get("model_config_data") or {})
    if not raw_mc.get("model"):
        cfg = await config_service.get_effective_config(db)
        raw_mc["model"] = resolve_default_model(cfg)
    model_cfg = normalize_model_config(raw_mc)

    p = PromptTemplate(
        id=str(uuid.uuid4()),
        name=str(data.get("name") or "新建提示词").strip()[:160] or "新建提示词",
        category=str(data.get("category") or "自定义").strip()[:60] or "自定义",
        description=str(data.get("description") or ""),
        owner_id=user.get("user_id"),
        author_name=user.get("display_name") or user.get("username") or "",
        visibility=vis,
        allowed_departments=(
            normalize_str_list(data.get("allowed_departments"), limit=30, max_len=80)
            if vis == "department"
            else []
        ),
        tags=normalize_str_list(data.get("tags"), limit=15, max_len=40),
        is_pinned=bool(data.get("is_pinned", False)),
        status="draft",
        current_version=0,
        system_message=sys_msg,
        user_template=usr_tpl,
        variables=vars_list,
        variable_schema=var_schema,
        variable_values=var_values,
        model_cfg=model_cfg,
        default_kb_ids=normalize_str_list(data.get("default_kb_ids"), limit=20, max_len=64),
        test_cases=normalize_test_cases(data.get("test_cases")),
        tools=list(data.get("tools") or []),
    )
    db.add(p)
    await db.commit()
    await db.refresh(p)
    return _serialize_prompt(p, [], user=user)


def _apply_prompt_updates(
    p: PromptTemplate, updates: dict[str, Any], user: dict[str, Any] | None
) -> None:
    if updates.get("name") is not None:
        clean_name = str(updates["name"]).strip()[:160]
        if not clean_name:
            raise BadRequestError("提示词名称不能为空")
        p.name = clean_name
    if updates.get("category") is not None:
        p.category = str(updates["category"]).strip()[:60] or "自定义"
    if updates.get("description") is not None:
        p.description = str(updates["description"])
    if updates.get("visibility") is not None:
        target_vis = normalize_visibility(updates["visibility"])
        if target_vis != "private" and not _has_manage_permission(user):
            raise ForbiddenError("仅具备 prompts.manage 权限的管理员可将模板设为共享可见")
        p.visibility = target_vis
        if target_vis != "department":
            p.allowed_departments = []
    if updates.get("allowed_departments") is not None and (
        p.visibility == "department" or _has_manage_permission(user)
    ):
        p.allowed_departments = normalize_str_list(
            updates["allowed_departments"], limit=30, max_len=80
        )
    if updates.get("tags") is not None:
        p.tags = normalize_str_list(updates["tags"], limit=15, max_len=40)
    if updates.get("is_pinned") is not None:
        p.is_pinned = bool(updates["is_pinned"])
    if updates.get("system_message") is not None:
        p.system_message = str(updates["system_message"])
    if updates.get("user_template") is not None:
        p.user_template = str(updates["user_template"])

    if (
        updates.get("variable_schema") is not None
        or updates.get("variables") is not None
        or updates.get("system_message") is not None
        or updates.get("user_template") is not None
    ):
        detected = extract_variables_multi(p.system_message, p.user_template)
        if updates.get("variables") is not None:
            for v in updates["variables"]:
                cv = str(v or "").strip()
                if cv and cv not in detected:
                    detected.append(cv)
        raw_schema = updates.get("variable_schema")
        existing_schema = (
            list(p.variable_schema) if isinstance(p.variable_schema, list) else []
        )
        schema_source = raw_schema if raw_schema is not None else existing_schema
        norm_schema, synced_vars = normalize_variable_schema(schema_source, detected)
        p.variable_schema = norm_schema
        p.variables = synced_vars

    if updates.get("variable_values") is not None:
        p.variable_values = {
            str(k): "" if v is None else str(v)
            for k, v in dict(updates["variable_values"]).items()
        }
    if updates.get("model_config") is not None or updates.get("model_config_data") is not None:
        patch_mc = updates.get("model_config") or updates.get("model_config_data") or {}
        p.model_cfg = normalize_model_config(patch_mc, base=p.model_cfg or {})
    if updates.get("default_kb_ids") is not None:
        p.default_kb_ids = normalize_str_list(updates["default_kb_ids"], limit=20, max_len=64)
    if updates.get("test_cases") is not None:
        p.test_cases = normalize_test_cases(updates["test_cases"])
    if updates.get("tools") is not None:
        p.tools = list(updates["tools"])


async def update_prompt(
    db: AsyncSession,
    prompt_id: str,
    updates: dict[str, Any],
    user: dict[str, Any] | None = None,
) -> dict[str, Any]:
    p = await _get_prompt_row(db, prompt_id)
    assert_can_write_prompt(p, user)
    _apply_prompt_updates(p, updates, user)
    await db.commit()
    await db.refresh(p)
    ver_map, bound_map, eval_map, stats_map = await _load_enrichment_maps(db, [p])
    return _serialize_prompt(
        p,
        ver_map.get(p.id, []),
        user=user,
        bound_agents=bound_map.get(p.id, []),
        eval_run_count=eval_map.get(p.id, 0),
        stats=stats_map.get(p.id),
    )


async def delete_prompt(
    db: AsyncSession,
    prompt_id: str,
    user: dict[str, Any] | None = None,
    *,
    force: bool = False,
) -> dict[str, Any]:
    p = await _get_prompt_row(db, prompt_id)
    assert_can_write_prompt(p, user)
    bound_rows = (
        await db.execute(
            select(AgentProfile.id, AgentProfile.name).where(
                AgentProfile.prompt_template_id == p.id
            )
        )
    ).all()
    if bound_rows and not force:
        names = "、".join(str(name) for _, name in bound_rows[:5])
        raise ConflictError(
            f"该提示词正被 {len(bound_rows)} 个智能体引用（{names}），请确认解绑后再删除",
            code="PROMPT_IN_USE",
        )
    unbound_count = 0
    if bound_rows and force:
        await db.execute(
            update(AgentProfile)
            .where(AgentProfile.prompt_template_id == p.id)
            .values(prompt_template_id=None)
        )
        unbound_count = len(bound_rows)
    await db.delete(p)
    await db.commit()
    return {"status": "deleted", "unbound_agents": unbound_count}


async def publish_prompt(
    db: AsyncSession,
    prompt_id: str,
    *,
    note: str,
    version_tag: str = "",
    updates: dict[str, Any] | None = None,
    user: dict[str, Any],
) -> dict[str, Any]:
    p = await _get_prompt_row(db, prompt_id)
    assert_can_write_prompt(p, user)
    if updates:
        _apply_prompt_updates(p, updates, user)
    next_ver = int(p.current_version or 0) + 1
    now = _utcnow()
    ver = PromptVersion(
        prompt_id=p.id,
        version=next_ver,
        version_tag=str(version_tag or "").strip()[:40],
        status="published",
        author_id=user.get("user_id"),
        author_name=user.get("display_name") or user.get("username") or "",
        note=(note or f"发布版本 v{next_ver}")[:240],
        system_message=p.system_message,
        user_template=p.user_template or "",
        variables=list(p.variables or []),
        variable_schema=copy.deepcopy(p.variable_schema or []),
        variable_values=dict(p.variable_values or {}),
        model_cfg=dict(p.model_cfg or DEFAULT_MODEL_CONFIG),
        default_kb_ids=list(p.default_kb_ids or []),
        tags=list(p.tags or []),
        tools=list(p.tools or []),
    )
    db.add(ver)
    p.current_version = next_ver
    p.status = "published"
    p.published_at = now
    await db.commit()
    await db.refresh(p)
    ver_map, bound_map, eval_map, stats_map = await _load_enrichment_maps(db, [p])
    return _serialize_prompt(
        p,
        ver_map.get(p.id, []),
        user=user,
        bound_agents=bound_map.get(p.id, []),
        eval_run_count=eval_map.get(p.id, 0),
        stats=stats_map.get(p.id),
    )


async def update_prompt_status(
    db: AsyncSession,
    prompt_id: str,
    status: str,
    user: dict[str, Any] | None = None,
) -> dict[str, Any]:
    p = await _get_prompt_row(db, prompt_id)
    assert_can_write_prompt(p, user)
    target = normalize_status(status)
    if target not in _VALID_STATUSES:
        raise BadRequestError(f"不支持的状态: {status}")
    if target == "published" and int(p.current_version or 0) <= 0:
        raise BadRequestError("尚未发布过版本，请先点击「发布版本」")
    p.status = target
    await db.commit()
    await db.refresh(p)
    ver_map, bound_map, eval_map, stats_map = await _load_enrichment_maps(db, [p])
    return _serialize_prompt(
        p,
        ver_map.get(p.id, []),
        user=user,
        bound_agents=bound_map.get(p.id, []),
        eval_run_count=eval_map.get(p.id, 0),
        stats=stats_map.get(p.id),
    )


async def clone_prompt(
    db: AsyncSession,
    prompt_id: str,
    user: dict[str, Any],
    *,
    name: str = "",
    visibility: str | None = None,
) -> dict[str, Any]:
    src = await _get_prompt_row(db, prompt_id)
    assert_can_read_prompt(src, user)
    target_vis = resolve_create_visibility(visibility, user)
    new_name = (name or "").strip()[:160] or f"{src.name[:145]}（副本）"
    return await create_prompt(
        db,
        data={
            "name": new_name,
            "category": src.category,
            "description": src.description,
            "visibility": target_vis,
            "allowed_departments": (
                list(src.allowed_departments or []) if target_vis == "department" else []
            ),
            "tags": list(src.tags or []),
            "system_message": src.system_message,
            "user_template": src.user_template,
            "variables": list(src.variables or []),
            "variable_schema": copy.deepcopy(src.variable_schema or []),
            "variable_values": dict(src.variable_values or {}),
            "model_config": copy.deepcopy(src.model_cfg or {}),
            "default_kb_ids": list(src.default_kb_ids or []),
            "test_cases": copy.deepcopy(src.test_cases or []),
            "tools": copy.deepcopy(src.tools or []),
        },
        user=user,
    )


async def export_prompt(
    db: AsyncSession, prompt_id: str, user: dict[str, Any] | None = None
) -> dict[str, Any]:
    p = await _get_prompt_row(db, prompt_id)
    assert_can_read_prompt(p, user)
    return {
        "schema_version": "2.5",
        "exported_at": _iso(_utcnow()),
        "prompt": {
            "name": p.name,
            "category": p.category,
            "description": p.description,
            "visibility": normalize_visibility(p.visibility),
            "tags": list(p.tags or []),
            "system_message": p.system_message,
            "user_template": p.user_template or "",
            "variables": list(p.variables or []),
            "variable_schema": copy.deepcopy(p.variable_schema or []),
            "variable_values": dict(p.variable_values or {}),
            "model_config": normalize_model_config(p.model_cfg or {}),
            "default_kb_ids": list(p.default_kb_ids or []),
            "test_cases": copy.deepcopy(p.test_cases or []),
            "tools": copy.deepcopy(p.tools or []),
        },
    }


async def import_prompt(
    db: AsyncSession, payload: dict[str, Any], user: dict[str, Any]
) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise BadRequestError("导入内容必须是 JSON 对象")
    inner = payload.get("prompt") if isinstance(payload.get("prompt"), dict) else payload
    if not inner.get("name") and not inner.get("system_message"):
        raise BadRequestError("导入 JSON 缺少 name 或 system_message 字段")
    vis = inner.get("visibility")
    if vis is not None and normalize_visibility(vis) != "private" and not _has_manage_permission(user):
        vis = "private"
    return await create_prompt(
        db,
        data={
            **inner,
            "visibility": vis,
        },
        user=user,
    )


async def list_prompt_versions(
    db: AsyncSession, prompt_id: str, user: dict[str, Any] | None = None
) -> list[dict[str, Any]]:
    p = await _get_prompt_row(db, prompt_id)
    assert_can_read_prompt(p, user)
    return [_serialize_version(v) for v in await _fetch_versions(db, p.id)]


def _build_diff_lines(from_text: str, to_text: str) -> tuple[list[dict[str, str]], int, int]:
    diff_iter = difflib.unified_diff(
        (from_text or "").splitlines(),
        (to_text or "").splitlines(),
        fromfile="before",
        tofile="after",
        lineterm="",
        n=3,
    )
    lines: list[dict[str, str]] = []
    added = 0
    removed = 0
    for line in diff_iter:
        if line.startswith("---") or line.startswith("+++"):
            continue
        if line.startswith("@@"):
            lines.append({"type": "hunk", "text": line})
        elif line.startswith("+"):
            added += 1
            lines.append({"type": "add", "text": line[1:]})
        elif line.startswith("-"):
            removed += 1
            lines.append({"type": "remove", "text": line[1:]})
        else:
            lines.append({"type": "context", "text": line[1:] if line.startswith(" ") else line})
    return lines, added, removed


def _snapshot_from_prompt(p: PromptTemplate) -> dict[str, Any]:
    return {
        "label": "当前草稿",
        "system_message": p.system_message or "",
        "user_template": p.user_template or "",
        "variables": list(p.variables or []),
        "model_config": normalize_model_config(p.model_cfg or {}),
        "default_kb_ids": list(p.default_kb_ids or []),
    }


def _snapshot_from_version(v: PromptVersion) -> dict[str, Any]:
    return {
        "label": f"v{v.version}" + (f" · {v.version_tag}" if getattr(v, "version_tag", "") else ""),
        "system_message": v.system_message or "",
        "user_template": getattr(v, "user_template", "") or "",
        "variables": list(v.variables or []),
        "model_config": normalize_model_config(v.model_cfg or {}),
        "default_kb_ids": list(getattr(v, "default_kb_ids", None) or []),
    }


async def _resolve_version_snapshot(
    db: AsyncSession, p: PromptTemplate, token: str
) -> dict[str, Any]:
    clean = str(token or "draft").strip().lower()
    if clean in ("draft", "current", ""):
        return _snapshot_from_prompt(p)
    try:
        vnum = int(clean.lstrip("v"))
    except ValueError as exc:
        raise BadRequestError(f"无效的版本标识: {token}") from exc
    row = (
        await db.execute(
            select(PromptVersion).where(
                PromptVersion.prompt_id == p.id, PromptVersion.version == vnum
            )
        )
    ).scalar_one_or_none()
    if not row:
        raise NotFoundError(f"版本 v{vnum} 不存在")
    return _snapshot_from_version(row)


async def diff_prompt_versions(
    db: AsyncSession,
    prompt_id: str,
    user: dict[str, Any] | None = None,
    *,
    from_ver: str,
    to_ver: str = "draft",
) -> dict[str, Any]:
    p = await _get_prompt_row(db, prompt_id)
    assert_can_read_prompt(p, user)
    left = await _resolve_version_snapshot(db, p, from_ver)
    right = await _resolve_version_snapshot(db, p, to_ver)

    sys_lines, sys_add, sys_rem = _build_diff_lines(
        left["system_message"], right["system_message"]
    )
    usr_lines, usr_add, usr_rem = _build_diff_lines(
        left["user_template"], right["user_template"]
    )

    config_changes: list[dict[str, Any]] = []
    for key in (
        "model",
        "format",
        "temperature",
        "max_tokens",
        "top_p",
        "presence_penalty",
        "frequency_penalty",
        "json_schema",
    ):
        lv = left["model_config"].get(key)
        rv = right["model_config"].get(key)
        if lv != rv:
            config_changes.append({"field": key, "before": lv, "after": rv})

    lv_vars = set(left["variables"])
    rv_vars = set(right["variables"])
    lkbs = set(left["default_kb_ids"])
    rkbs = set(right["default_kb_ids"])

    return {
        "from_version": from_ver,
        "to_version": to_ver,
        "from_label": left["label"],
        "to_label": right["label"],
        "system_diff_lines": sys_lines,
        "user_diff_lines": usr_lines,
        "added_lines": sys_add + usr_add,
        "removed_lines": sys_rem + usr_rem,
        "config_changes": config_changes,
        "variable_changes": {
            "added": sorted(rv_vars - lv_vars),
            "removed": sorted(lv_vars - rv_vars),
        },
        "kb_changes": {
            "added": sorted(rkbs - lkbs),
            "removed": sorted(lkbs - rkbs),
        },
    }


async def rollback_prompt_version(
    db: AsyncSession,
    prompt_id: str,
    version: int,
    user: dict[str, Any],
    *,
    as_draft: bool = False,
    note: str = "",
) -> dict[str, Any]:
    p = await _get_prompt_row(db, prompt_id)
    assert_can_write_prompt(p, user)
    target = (
        await db.execute(
            select(PromptVersion).where(
                PromptVersion.prompt_id == p.id, PromptVersion.version == version
            )
        )
    ).scalar_one_or_none()
    if not target:
        raise NotFoundError(f"版本 v{version} 不存在")

    p.system_message = target.system_message
    p.user_template = getattr(target, "user_template", "") or ""
    p.variables = list(target.variables or [])
    p.variable_schema = copy.deepcopy(getattr(target, "variable_schema", None) or [])
    if getattr(target, "variable_values", None):
        p.variable_values = dict(target.variable_values)
    p.model_cfg = normalize_model_config(target.model_cfg or {})
    p.default_kb_ids = list(getattr(target, "default_kb_ids", None) or [])
    if getattr(target, "tags", None):
        p.tags = list(target.tags)
    p.tools = list(target.tools or [])

    if not as_draft:
        next_ver = int(p.current_version or 0) + 1
        snap = PromptVersion(
            prompt_id=p.id,
            version=next_ver,
            version_tag=f"rollback-v{version}",
            status="published",
            author_id=user.get("user_id"),
            author_name=user.get("display_name") or user.get("username") or "",
            note=(note or f"回滚至 v{version}")[:240],
            system_message=p.system_message,
            user_template=p.user_template,
            variables=list(p.variables or []),
            variable_schema=copy.deepcopy(p.variable_schema or []),
            variable_values=dict(p.variable_values or {}),
            model_cfg=dict(p.model_cfg or {}),
            default_kb_ids=list(p.default_kb_ids or []),
            tags=list(p.tags or []),
            tools=list(p.tools or []),
        )
        db.add(snap)
        p.current_version = next_ver
        p.status = "published"
        p.published_at = _utcnow()

    await db.commit()
    await db.refresh(p)
    ver_map, bound_map, eval_map, stats_map = await _load_enrichment_maps(db, [p])
    return _serialize_prompt(
        p,
        ver_map.get(p.id, []),
        user=user,
        bound_agents=bound_map.get(p.id, []),
        eval_run_count=eval_map.get(p.id, 0),
        stats=stats_map.get(p.id),
    )


# ── Render Preview & Variable Resolution ──────────────────────────────────


def resolve_render_payload(
    p: PromptTemplate,
    *,
    variable_values: dict[str, Any] | None = None,
    message: str = "",
    system_override: str | None = None,
    user_override: str | None = None,
    version_row: PromptVersion | None = None,
) -> dict[str, Any]:
    sys_tpl = (
        system_override
        if system_override is not None
        else (version_row.system_message if version_row else p.system_message)
    ) or ""
    usr_tpl = (
        user_override
        if user_override is not None
        else (getattr(version_row, "user_template", "") if version_row else p.user_template)
    ) or ""
    raw_schema = (
        getattr(version_row, "variable_schema", None)
        if version_row is not None
        else p.variable_schema
    )
    detected = extract_variables_multi(sys_tpl, usr_tpl)
    schema, _ = normalize_variable_schema(raw_schema, detected)

    merged: dict[str, Any] = {}
    for spec in schema:
        if spec.get("default"):
            merged[spec["name"]] = spec["default"]
    base_vals = (
        getattr(version_row, "variable_values", None)
        if version_row is not None
        else p.variable_values
    )
    if isinstance(base_vals, dict):
        for k, v in base_vals.items():
            if v is not None and str(v) != "":
                merged[k] = v
    if isinstance(variable_values, dict):
        for k, v in variable_values.items():
            if v is not None and str(v) != "":
                merged[k] = v

    clean_msg = (message or "").strip()
    if usr_tpl:
        for placeholder in ("input", "message"):
            if placeholder in detected and placeholder not in merged and clean_msg:
                merged[placeholder] = clean_msg

    rendered_system = render_template(sys_tpl, merged)
    rendered_user = render_template(usr_tpl, merged) if usr_tpl else ""

    if usr_tpl:
        has_msg_var = "input" in detected or "message" in detected
        if has_msg_var:
            effective_user = rendered_user
        elif clean_msg:
            effective_user = f"{rendered_user}\n\n{clean_msg}".strip()
        else:
            effective_user = rendered_user
    else:
        effective_user = clean_msg

    missing_required: list[str] = []
    for spec in schema:
        name = spec["name"]
        if name in ("input", "message"):
            continue
        if spec.get("required") and not str(merged.get(name) or "").strip():
            missing_required.append(name)

    unresolved = extract_variables_multi(rendered_system, effective_user)

    return {
        "rendered_system": rendered_system,
        "rendered_user": rendered_user,
        "effective_user_message": effective_user,
        "merged_variables": merged,
        "missing_required": missing_required,
        "unresolved_variables": unresolved,
        "estimated_tokens": estimate_tokens(rendered_system) + estimate_tokens(effective_user),
    }


async def preview_render(
    db: AsyncSession,
    prompt_id: str,
    user: dict[str, Any] | None,
    *,
    system_message: str | None = None,
    user_template: str | None = None,
    message: str = "",
    variable_values: dict[str, Any] | None = None,
    version: int | None = None,
) -> dict[str, Any]:
    p = await _get_prompt_row(db, prompt_id)
    assert_can_read_prompt(p, user)
    vrow: PromptVersion | None = None
    if version is not None:
        vrow = (
            await db.execute(
                select(PromptVersion).where(
                    PromptVersion.prompt_id == p.id, PromptVersion.version == version
                )
            )
        ).scalar_one_or_none()
        if not vrow:
            raise NotFoundError(f"版本 v{version} 不存在")
    return resolve_render_payload(
        p,
        variable_values=variable_values,
        message=message,
        system_override=system_message,
        user_override=user_template,
        version_row=vrow,
    )


# ── AI Generate & Directed Optimize ───────────────────────────────────────


async def generate_prompt_draft(
    db: AsyncSession,
    *,
    idea: str,
    user: dict[str, Any],
    category: str = "",
    visibility: str | None = None,
    target_model: str = "",
    fmt: str = "text",
) -> dict[str, Any]:
    clean_idea = idea.strip()
    target_vis = resolve_create_visibility(visibility, user)
    cfg = await config_service.get_effective_config(db)
    resolved_model = (target_model or "").strip() or resolve_default_model(cfg)
    resolved_fmt = fmt if fmt in _VALID_FORMATS else "text"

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
    user_template = "请围绕以下需求展开处理：\n{{input}}"
    variables = ["context_summary", "target_goal", "output_style", "input"]
    variable_values = {
        "context_summary": clean_idea,
        "target_goal": "输出准确、带引用依据且可直接落地的结论",
        "output_style": "结构化 Markdown 列表 + 结论表" if resolved_fmt == "text" else "严格 JSON 对象",
    }
    json_schema: dict[str, Any] | None = None
    if resolved_fmt == "json_schema":
        json_schema = {
            "type": "object",
            "properties": {
                "summary": {"type": "string"},
                "key_points": {"type": "array", "items": {"type": "string"}},
                "risks": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["summary", "key_points", "risks"],
        }

    if _llm_configured(cfg):
        try:
            llm = build_chat_model({**cfg, "llm_model": resolved_model}, streaming=False)
            resp = await llm.ainvoke(
                [
                    SystemMessage(
                        content=(
                            "你是 Prompt 工程专家。根据用户需求生成 JSON 对象，字段包含："
                            "name (<=20字), description (<=60字), system_message (含 {{变量名}} 占位符), "
                            "user_template (可选，含 {{input}}), variables (字符串数组)。只输出合法 JSON。"
                        )
                    ),
                    HumanMessage(content=f"场景需求：{clean_idea}\n期望输出格式：{resolved_fmt}"),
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
                if parsed.get("user_template") is not None:
                    user_template = str(parsed["user_template"])
                variables = list(
                    parsed.get("variables") or extract_variables_multi(system_message, user_template)
                )
                variable_values = {v: "" for v in variables if v != "input"}
        except Exception as exc:
            logger.warning("prompt_generate_llm_fallback", error=str(exc)[:180])

    variable_schema, synced_vars = normalize_variable_schema(None, variables)
    test_cases = [
        {
            "id": f"tc-{uuid.uuid4().hex[:8]}",
            "name": "基础场景用例",
            "message": clean_idea[:200],
            "variable_values": {k: v for k, v in variable_values.items() if v},
            "expected": "准确响应业务需求并保持输出结构规范",
            "kb_ids": [],
        }
    ]

    return await create_prompt(
        db,
        data={
            "name": name,
            "category": (category or "AI 生成").strip()[:60] or "AI 生成",
            "description": description,
            "visibility": target_vis,
            "tags": ["AI生成"] + (["JSON"] if resolved_fmt != "text" else []),
            "system_message": system_message,
            "user_template": user_template,
            "variables": synced_vars,
            "variable_schema": variable_schema,
            "variable_values": variable_values,
            "model_config": {
                **DEFAULT_MODEL_CONFIG,
                "model": resolved_model,
                "format": resolved_fmt,
                "json_schema": json_schema,
            },
            "test_cases": test_cases,
            "tools": [
                {
                    "id": "tool-kb-all",
                    "type": "kb",
                    "name": "企业知识库检索",
                    "description": "Hybrid 混合检索",
                }
            ],
        },
        user=user,
    )


async def optimize_prompt(
    db: AsyncSession,
    prompt_id: str,
    user: dict[str, Any] | None = None,
    *,
    goal: str = "guardrails",
    custom_instruction: str = "",
    system_message: str | None = None,
    user_template: str | None = None,
) -> dict[str, Any]:
    p = await _get_prompt_row(db, prompt_id)
    assert_can_write_prompt(p, user)

    cfg = await config_service.get_effective_config(db)
    base_msg = system_message if system_message is not None else (p.system_message or "")
    base_user_tpl = user_template if user_template is not None else (p.user_template or "")
    clean_goal = goal.strip().lower() if goal else "guardrails"
    suggestions: list[str] = []
    additions: list[str] = []
    heading = "## 事实性与边界约束"

    if clean_goal == "rag_citation":
        heading = "## 知识库引用与溯源规范"
        suggestions = [
            "要求每个关键事实、数值与制度结论附带来源文档名与切片编号。",
            "区分「知识库原文依据」与「分析推断」，无依据时明确说明未查到。",
        ]
        additions = [
            "- 关键结论须标注来源文档名称与章节/切片编号。",
            "- 若知识库未检索到依据，必须如实说明「当前知识库中暂未找到相关依据」，严禁编造。",
        ]
    elif clean_goal == "structured":
        heading = "## 输出结构规范"
        suggestions = [
            "明确标题层级、表格列定义与必填字段，提升下游消费一致性。",
            "约束缺失信息统一使用「待确认」占位，避免跳过字段。",
        ]
        additions = [
            "- 严格使用结构化输出（标题层级 / 表格或合法 JSON），结论前置。",
            "- 缺少明确信息时字段统一标记为「待确认」，禁止省略键名。",
        ]
    elif clean_goal == "concise":
        heading = "## 精简表达要求"
        suggestions = [
            "合并重复约束并移除寒暄与冗余过渡句，降低输入/输出 Token。",
        ]
        cleaned_lines = [line.strip() for line in base_msg.splitlines()]
        compact_lines: list[str] = []
        prev_blank = False
        for ln in cleaned_lines:
            if not ln:
                if not prev_blank:
                    compact_lines.append("")
                prev_blank = True
            else:
                compact_lines.append(ln)
                prev_blank = False
        optimized = "\n".join(compact_lines).strip()
        if "简洁" not in optimized:
            optimized = f"{optimized}\n\n{heading}\n- 直接输出核心结论与依据，避免开场寒暄。"
    elif clean_goal == "few_shot":
        heading = "## 输出示例（Few-Shot）"
        suggestions = [
            "追加标准输入/输出示例锚点，显著降低模型格式漂移。",
        ]
        additions = [
            "- 输入示例：请总结核心约束与下一步行动。",
            "- 输出示例：**结论**：…  \n  **依据**：`[文档名 #切片]`  \n  **行动项**：1) …",
        ]
    elif clean_goal == "custom" and custom_instruction.strip():
        heading = "## 自定义优化约束"
        suggestions = [f"已按自定义指令补充约束：{custom_instruction.strip()[:120]}"]
        additions = [f"- {custom_instruction.strip()}"]
    else:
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

    if clean_goal != "concise":
        optimized = (
            f"{base_msg.rstrip()}\n\n{heading}\n" + "\n".join(additions)
            if additions
            else base_msg
        )

    optimized_user_tpl = base_user_tpl

    if _llm_configured(cfg):
        try:
            llm = build_chat_model(cfg, streaming=False)
            goal_hint = (
                custom_instruction.strip()
                if clean_goal == "custom" and custom_instruction.strip()
                else clean_goal
            )
            resp = await llm.ainvoke(
                [
                    SystemMessage(
                        content=(
                            "你是资深 Prompt 优化师。根据优化目标改写提示词并输出合法 JSON："
                            "{suggestions: string[], optimized_system_message: string, "
                            "optimized_user_template: string}。保留原有 {{变量}} 占位符。"
                        )
                    ),
                    HumanMessage(
                        content=(
                            f"优化目标：{goal_hint}\n"
                            f"原始 System Prompt:\n{base_msg}\n\n"
                            f"原始 User Template:\n{base_user_tpl}\n\n"
                            f"已声明变量: {p.variables}"
                        )
                    ),
                ]
            )
            raw = str(getattr(resp, "content", "") or "").strip()
            if raw.startswith("```"):
                raw = re.sub(r"^```(?:json)?|```$", "", raw, flags=re.MULTILINE).strip()
            parsed = json.loads(raw)
            if isinstance(parsed, dict) and parsed.get("optimized_system_message"):
                suggestions = [str(s) for s in (parsed.get("suggestions") or suggestions)]
                optimized = str(parsed["optimized_system_message"])
                if parsed.get("optimized_user_template") is not None:
                    optimized_user_tpl = str(parsed["optimized_user_template"])
        except Exception as exc:
            logger.warning("prompt_optimize_llm_fallback", error=str(exc)[:180])

    diff_lines, added_cnt, removed_cnt = _build_diff_lines(base_msg, optimized)
    diff_preview = (
        "\n".join(
            (
                f"+ {d['text']}"
                if d["type"] == "add"
                else f"- {d['text']}"
                if d["type"] == "remove"
                else d["text"]
            )
            for d in diff_lines
        )
        if diff_lines
        else "（无需追加条款）"
    )
    token_delta = estimate_tokens(optimized) - estimate_tokens(base_msg)

    return {
        "prompt_id": p.id,
        "goal": clean_goal,
        "suggestions": suggestions,
        "diff_preview": diff_preview,
        "diff_lines": diff_lines,
        "added_lines": added_cnt,
        "removed_lines": removed_cnt,
        "estimated_token_delta": token_delta,
        "optimized_system_message": optimized,
        "optimized_user_template": optimized_user_tpl,
    }


# ── Structured Output Validation ──────────────────────────────────────────


def _strip_json_fences(raw_text: str) -> str:
    txt = (raw_text or "").strip()
    if txt.startswith("```"):
        txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt, flags=re.MULTILINE | re.IGNORECASE).strip()
    return txt


def validate_structured_output(
    text: str, fmt: str, json_schema: dict[str, Any] | None
) -> dict[str, Any] | None:
    clean_fmt = (fmt or "text").strip().lower()
    if clean_fmt == "text":
        return None
    stripped = _strip_json_fences(text)
    if not stripped:
        return {"valid": False, "format": clean_fmt, "errors": ["输出为空，无法解析为 JSON"]}
    try:
        parsed = json.loads(stripped)
    except Exception as exc:
        return {
            "valid": False,
            "format": clean_fmt,
            "errors": [f"JSON 语法错误: {str(exc)[:180]}"],
        }

    errors: list[str] = []
    if clean_fmt == "json_schema" and isinstance(json_schema, dict) and json_schema:
        schema_body = (
            json_schema["schema"]
            if "schema" in json_schema and isinstance(json_schema.get("schema"), dict)
            else json_schema
        )
        try:
            import jsonschema

            validator = jsonschema.Draft7Validator(schema_body)
            for err in sorted(validator.iter_errors(parsed), key=lambda e: str(list(e.path))):
                path_str = ".".join(str(x) for x in err.path) or "$"
                errors.append(f"{path_str}: {err.message}")
                if len(errors) >= 10:
                    break
        except Exception as exc:
            errors.append(f"Schema 校验异常: {str(exc)[:160]}")

    return {
        "valid": len(errors) == 0,
        "format": clean_fmt,
        "errors": errors,
        "parsed_preview": json.dumps(parsed, ensure_ascii=False, indent=2)[:2000],
    }


def _build_mock_json_from_schema(json_schema: dict[str, Any] | None, message: str) -> str:
    if isinstance(json_schema, dict) and json_schema:
        schema_body = (
            json_schema["schema"]
            if "schema" in json_schema and isinstance(json_schema.get("schema"), dict)
            else json_schema
        )
        props = schema_body.get("properties")
        if isinstance(props, dict) and props:
            obj: dict[str, Any] = {}
            for k, spec in props.items():
                stype = str((spec or {}).get("type") or "string") if isinstance(spec, dict) else "string"
                if stype == "array":
                    item_spec = spec.get("items") if isinstance(spec, dict) else {}
                    if isinstance(item_spec, dict) and item_spec.get("type") == "object":
                        sub_props = item_spec.get("properties") or {}
                        sub_obj: dict[str, Any] = {}
                        for sk, sv in sub_props.items():
                            sub_t = sv.get("type", "string") if isinstance(sv, dict) else "string"
                            sub_obj[sk] = 0 if sub_t in ("integer", "number") else False if sub_t == "boolean" else f"示例 {sk}"
                        obj[k] = [sub_obj]
                    else:
                        obj[k] = [f"关于「{message[:20]}」的要点"]
                elif stype in ("integer", "number"):
                    obj[k] = 1
                elif stype == "boolean":
                    obj[k] = True
                elif stype == "object":
                    obj[k] = {}
                else:
                    obj[k] = f"离线模拟：{message[:60] or k}"
            return json.dumps(obj, ensure_ascii=False, indent=2)
    return json.dumps(
        {
            "summary": f"离线模拟响应：{message[:80]}",
            "mode": "offline_fallback",
            "key_points": ["已成功渲染系统提示词与变量", "配置外部 LLM Key 后可获得真实模型输出"],
        },
        ensure_ascii=False,
        indent=2,
    )


# ── Streaming Engine (Playground & Dual-Mode Compare) ─────────────────────


def _sse(event: str, data: Any) -> str:
    return f"data: {json.dumps({'event': event, 'data': data}, ensure_ascii=False)}\n\n"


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


def _build_history_messages(history: list[dict[str, str]] | None) -> list[BaseMessage]:
    msgs: list[BaseMessage] = []
    if not history:
        return msgs
    for turn in history[-16:]:
        if not isinstance(turn, dict):
            continue
        role = str(turn.get("role") or "").strip().lower()
        content = str(turn.get("content") or "").strip()
        if not content:
            continue
        if role == "user":
            msgs.append(HumanMessage(content=content))
        elif role == "assistant":
            msgs.append(AIMessage(content=content))
    return msgs


async def _run_single_model_text(
    *,
    model_name: str,
    rendered_system: str,
    message: str,
    cfg: dict[str, Any],
    context_note: str = "",
    temperature: float | None = None,
    max_tokens: int | None = None,
    top_p: float | None = None,
    presence_penalty: float | None = None,
    frequency_penalty: float | None = None,
    response_format: str = "text",
    json_schema: dict[str, Any] | None = None,
    history: list[dict[str, str]] | None = None,
) -> AsyncGenerator[tuple[str, Any], None]:
    t0 = time.perf_counter()
    fmt = (response_format or "text").strip().lower()
    sys_content = rendered_system + context_note
    if fmt == "json_object":
        sys_content += "\n\n【输出约束】请仅输出合法的 JSON 对象，不要包含额外解释文本。"
    elif fmt == "json_schema" and isinstance(json_schema, dict) and json_schema:
        sys_content += (
            "\n\n【输出约束】请严格按照以下 JSON Schema 输出合法 JSON：\n"
            + json.dumps(json_schema, ensure_ascii=False)
        )

    if _llm_configured(cfg):
        run_cfg = {
            **cfg,
            "llm_model": model_name or cfg.get("llm_model"),
            "llm_response_format": fmt,
            "llm_json_schema": json_schema,
        }
        if temperature is not None:
            run_cfg["llm_temperature"] = float(temperature)
        if max_tokens is not None and int(max_tokens) > 0:
            run_cfg["llm_max_tokens"] = int(max_tokens)
        if top_p is not None:
            run_cfg["llm_top_p"] = float(top_p)
        if presence_penalty is not None:
            run_cfg["llm_presence_penalty"] = float(presence_penalty)
        if frequency_penalty is not None:
            run_cfg["llm_frequency_penalty"] = float(frequency_penalty)
        llm = build_chat_model(run_cfg, streaming=True)
        msgs: list[BaseMessage] = [
            SystemMessage(content=sys_content),
            *_build_history_messages(history),
            HumanMessage(content=message),
        ]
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
                "prompt_tokens": prompt_tokens or estimate_tokens(sys_content + message),
                "completion_tokens": completion_tokens or estimate_tokens(full),
                "text": full,
            },
        )
        return

    # Deterministic offline fallback when no LLM API key is configured (dev/test environments)
    if fmt in ("json_object", "json_schema"):
        sample = _build_mock_json_from_schema(json_schema, message)
    else:
        sample = (
            f"### 模拟响应（{model_name} · 未配置外部 LLM Key）\n\n"
            f"已成功渲染 System Prompt（共 {len(rendered_system)} 字符）并代入变量"
            + (f"（含 {len(history)} 条历史消息）" if history else "")
            + f"。\n\n针对测试输入「{message[:120]}」：\n"
            "1. 建议将核心结论前置，并在关键数值后附文档章节出处。\n"
            "2. 当前为离线回退模式，在「系统设置」填入 LLM API Key 后即可切换真实模型流式响应。"
        )
    for idx in range(0, len(sample), 18):
        yield ("token", sample[idx : idx + 18])
        await asyncio.sleep(0.008)
    latency = max(12, int((time.perf_counter() - t0) * 1000))
    yield (
        "meta",
        {
            "model": model_name,
            "latency_ms": latency,
            "ttft_ms": max(5, latency // 3),
            "prompt_tokens": estimate_tokens(sys_content + message),
            "completion_tokens": estimate_tokens(sample),
            "text": sample,
        },
    )


async def _retrieve_kb_context(
    db: AsyncSession,
    *,
    user: dict[str, Any],
    kb_ids: list[str] | None,
    query: str,
    cfg: dict[str, Any],
    top_k: int = 4,
) -> tuple[str, list[dict[str, Any]]]:
    if not kb_ids:
        return "", []
    allowed_kbs = await retrieval_service.get_allowed_kb_ids(
        db, user, kb_ids, admin_bypass=False
    )
    if not allowed_kbs:
        return "", []
    hits = await retrieval_service.retrieve(
        db, query=query, allowed_kb_ids=allowed_kbs, cfg=cfg, top_k=max(1, min(20, top_k))
    )
    if not hits:
        return "", []
    sources_out = [
        {
            "index": idx + 1,
            "source": h["source"],
            "kb_name": h.get("kb_name", ""),
            "chunk_index": h.get("chunk_index", 0),
            "score": round(float(h.get("score") or 0.0), 3),
            "content": str(h.get("content") or "")[:360],
        }
        for idx, h in enumerate(hits)
    ]
    snippet = "\n".join(
        f"[{h['source']} #{h.get('chunk_index', 0)}] {str(h.get('content') or '')[:260]}"
        for h in hits
    )
    return f"\n\n## 参考知识库切片\n{snippet}", sources_out


async def _resolve_exec_side(
    db: AsyncSession,
    p: PromptTemplate,
    cfg: dict[str, Any],
    *,
    side_spec: dict[str, Any] | None,
    message: str,
    variable_values: dict[str, Any],
    fallback_model: str | None = None,
    fallback_label: str = "",
) -> dict[str, Any]:
    spec = side_spec or {}
    ver_token = spec.get("version")
    vrow: PromptVersion | None = None
    ver_label = "draft"
    if ver_token is not None and str(ver_token).strip().lower() not in ("", "draft", "current"):
        vnum = int(str(ver_token).lstrip("v"))
        vrow = (
            await db.execute(
                select(PromptVersion).where(
                    PromptVersion.prompt_id == p.id, PromptVersion.version == vnum
                )
            )
        ).scalar_one_or_none()
        if not vrow:
            raise NotFoundError(f"版本 v{vnum} 不存在")
        ver_label = f"v{vnum}"

    base_mc = normalize_model_config(vrow.model_cfg if vrow else (p.model_cfg or {}))
    override_mc = spec.get("model_config") if isinstance(spec.get("model_config"), dict) else {}
    merged_mc = normalize_model_config(override_mc, base=base_mc)

    model_name = (
        str(spec.get("model") or "").strip()
        or str(fallback_model or "").strip()
        or str(merged_mc.get("model") or "")
        or resolve_default_model(cfg)
    )
    temp = spec.get("temperature") if spec.get("temperature") is not None else merged_mc.get("temperature")
    max_tok = spec.get("max_tokens") if spec.get("max_tokens") is not None else merged_mc.get("max_tokens")
    top_p = spec.get("top_p") if spec.get("top_p") is not None else merged_mc.get("top_p")
    pres_p = (
        spec.get("presence_penalty")
        if spec.get("presence_penalty") is not None
        else merged_mc.get("presence_penalty")
    )
    freq_p = (
        spec.get("frequency_penalty")
        if spec.get("frequency_penalty") is not None
        else merged_mc.get("frequency_penalty")
    )
    fmt = str(spec.get("format") or merged_mc.get("format") or "text").strip().lower()
    json_schema = spec.get("json_schema") if "json_schema" in spec else merged_mc.get("json_schema")

    render_info = resolve_render_payload(
        p,
        variable_values=variable_values,
        message=message,
        system_override=spec.get("system_message"),
        user_override=spec.get("user_template"),
        version_row=vrow,
    )
    return {
        "label": str(spec.get("label") or fallback_label or ver_label),
        "version": ver_label,
        "model": model_name,
        "temperature": float(temp) if temp is not None else None,
        "max_tokens": int(max_tok) if max_tok is not None else None,
        "top_p": float(top_p) if top_p is not None else None,
        "presence_penalty": float(pres_p) if pres_p is not None else None,
        "frequency_penalty": float(freq_p) if freq_p is not None else None,
        "format": fmt,
        "json_schema": json_schema if isinstance(json_schema, dict) else None,
        "rendered_system": render_info["rendered_system"],
        "effective_user_message": render_info["effective_user_message"],
        "merged_variables": render_info["merged_variables"],
    }


async def stream_prompt_playground(
    db: AsyncSession,
    *,
    prompt_id: str,
    user: dict[str, Any],
    message: str,
    variable_values: dict[str, Any],
    history: list[dict[str, str]] | None = None,
    model_override: str | None = None,
    version: int | None = None,
    draft_override: dict[str, Any] | None = None,
    kb_ids: list[str] | None = None,
    top_k: int = 4,
) -> AsyncGenerator[str, None]:
    p = await _get_prompt_row(db, prompt_id)
    assert_can_read_prompt(p, user)
    cfg = await config_service.get_effective_config(db)

    side_spec: dict[str, Any] = dict(draft_override or {})
    if version is not None:
        side_spec["version"] = version
    if model_override:
        side_spec["model"] = model_override

    exec_side = await _resolve_exec_side(
        db,
        p,
        cfg,
        side_spec=side_spec,
        message=message,
        variable_values=variable_values,
        fallback_model=model_override,
    )
    effective_msg = exec_side["effective_user_message"] or message
    if not effective_msg.strip():
        raise BadRequestError("请输入测试问题或配置有效的 User 模板")

    context_note, sources_out = await _retrieve_kb_context(
        db, user=user, kb_ids=kb_ids, query=effective_msg, cfg=cfg, top_k=top_k
    )
    if sources_out:
        yield _sse("sources", sources_out)

    meta: dict[str, Any] = {}
    error_msg = ""
    try:
        async for ev, payload in _run_single_model_text(
            model_name=exec_side["model"],
            rendered_system=exec_side["rendered_system"],
            message=effective_msg,
            cfg=cfg,
            context_note=context_note,
            temperature=exec_side["temperature"],
            max_tokens=exec_side["max_tokens"],
            top_p=exec_side["top_p"],
            presence_penalty=exec_side["presence_penalty"],
            frequency_penalty=exec_side["frequency_penalty"],
            response_format=exec_side["format"],
            json_schema=exec_side["json_schema"],
            history=history,
        ):
            if ev == "token":
                yield _sse("token", payload)
            else:
                meta = payload
    except Exception as exc:
        error_msg = str(exc)[:240]
        logger.warning("prompt_playground_stream_error", error=error_msg)
        yield _sse("error", {"message": error_msg})

    full_text = str(meta.get("text") or "")
    validation = validate_structured_output(
        full_text, exec_side["format"], exec_side["json_schema"]
    )
    cost_micros = 0
    if meta:
        cost_micros = await usage_quota_service.estimate_cost_usd_micros_async(
            db,
            str(meta.get("model") or exec_side["model"]),
            int(meta.get("prompt_tokens") or 0),
            int(meta.get("completion_tokens") or 0),
        )

    source_names = [s["source"] for s in sources_out]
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
            model=str(meta.get("model") or exec_side["model"]),
            prompt_tokens=int(meta.get("prompt_tokens") or 0),
            completion_tokens=int(meta.get("completion_tokens") or 0),
            ttft_ms=int(meta.get("ttft_ms") or 0),
            latency_ms=int(meta.get("latency_ms") or 0),
            status="error" if error_msg else "ok",
            error_message=error_msg,
            query_preview=effective_msg[:280],
            response_preview=full_text[:600],
            trace_detail={
                "prompt_name": p.name,
                "prompt_version": exec_side["version"],
                "prompt_snapshot": exec_side["rendered_system"][:400],
                "sources": source_names,
                "variables": exec_side["merged_variables"],
                "format": exec_side["format"],
                "validation": validation,
                "spans": [
                    *(
                        [
                            {
                                "step": 1,
                                "action": "retrieval",
                                "name": "知识库上下文检索",
                                "source": "retrieval",
                                "input": effective_msg[:200],
                                "output": f"命中 {len(source_names)} 条切片",
                                "start_ms": 0,
                                "duration_ms": 0,
                                "meta": f"引用 {len(source_names)} 个来源",
                            }
                        ]
                        if source_names
                        else []
                    ),
                    {
                        "step": 2 if source_names else 1,
                        "action": "llm_response",
                        "name": f"Prompt 推理 · {meta.get('model') or exec_side['model']}",
                        "source": "llm",
                        "input": exec_side["rendered_system"][:300],
                        "output": full_text[:400],
                        "start_ms": 0,
                        "duration_ms": max(1, int(meta.get("latency_ms") or 0)),
                        "meta": f"TTFT {int(meta.get('ttft_ms') or 0)}ms · {int(meta.get('prompt_tokens') or 0) + int(meta.get('completion_tokens') or 0)} tok",
                    },
                ],
            },
        )
    if meta:
        usage_payload = {
            **{k: v for k, v in meta.items() if k != "text"},
            "cost_usd_micros": cost_micros,
            "estimated_cost_usd": round(cost_micros / 1_000_000, 6),
            "version": exec_side["version"],
            "validation": validation,
        }
        yield _sse("usage", usage_payload)
    yield _sse("done", {"prompt_id": prompt_id})


async def stream_prompt_compare(
    db: AsyncSession,
    *,
    prompt_id: str,
    user: dict[str, Any],
    message: str,
    variable_values: dict[str, Any],
    compare_mode: str = "models",
    model_a: str | None = None,
    model_b: str | None = None,
    side_a: dict[str, Any] | None = None,
    side_b: dict[str, Any] | None = None,
    kb_ids: list[str] | None = None,
    top_k: int = 4,
) -> AsyncGenerator[str, None]:
    p = await _get_prompt_row(db, prompt_id)
    assert_can_read_prompt(p, user)
    cfg = await config_service.get_effective_config(db)

    p_mc = p.model_cfg if isinstance(p.model_cfg, dict) else {}
    def_m_a = model_a or str(p_mc.get("model") or "") or resolve_default_model(cfg)
    def_m_b = model_b or (
        def_m_a if compare_mode == "versions" else resolve_compare_model_b(cfg, def_m_a)
    )

    spec_a = dict(side_a or {})
    spec_b = dict(side_b or {})
    if model_a and not spec_a.get("model"):
        spec_a["model"] = model_a
    if model_b and not spec_b.get("model"):
        spec_b["model"] = model_b

    exec_a = await _resolve_exec_side(
        db,
        p,
        cfg,
        side_spec=spec_a,
        message=message,
        variable_values=variable_values,
        fallback_model=def_m_a,
        fallback_label="基线",
    )
    exec_b = await _resolve_exec_side(
        db,
        p,
        cfg,
        side_spec=spec_b,
        message=message,
        variable_values=variable_values,
        fallback_model=def_m_b,
        fallback_label="候选",
    )

    query_for_kb = exec_a["effective_user_message"] or exec_b["effective_user_message"] or message
    if not query_for_kb.strip():
        raise BadRequestError("请输入测试问题或配置有效的 User 模板")

    context_note, sources_out = await _retrieve_kb_context(
        db, user=user, kb_ids=kb_ids, query=query_for_kb, cfg=cfg, top_k=top_k
    )
    if sources_out:
        yield _sse("sources", sources_out)

    queue: asyncio.Queue[tuple[str, Any]] = asyncio.Queue()
    metas: dict[str, dict[str, Any]] = {}
    errors: dict[str, str] = {}
    exec_map = {"a": exec_a, "b": exec_b}

    async def _pump(side: str) -> None:
        es = exec_map[side]
        try:
            async for ev, payload in _run_single_model_text(
                model_name=es["model"],
                rendered_system=es["rendered_system"],
                message=es["effective_user_message"] or message,
                cfg=cfg,
                context_note=context_note,
                temperature=es["temperature"],
                max_tokens=es["max_tokens"],
                top_p=es["top_p"],
                presence_penalty=es["presence_penalty"],
                frequency_penalty=es["frequency_penalty"],
                response_format=es["format"],
                json_schema=es["json_schema"],
            ):
                if ev == "token":
                    await queue.put((f"token_{side}", payload))
                else:
                    metas[side] = payload
                    val_res = validate_structured_output(
                        str(payload.get("text") or ""), es["format"], es["json_schema"]
                    )
                    cost_m = usage_quota_service.estimate_cost_usd_micros(
                        str(payload.get("model") or es["model"]),
                        int(payload.get("prompt_tokens") or 0),
                        int(payload.get("completion_tokens") or 0),
                    )
                    await queue.put(
                        (
                            f"meta_{side}",
                            {
                                **{k: v for k, v in payload.items() if k != "text"},
                                "label": es["label"],
                                "version": es["version"],
                                "cost_usd_micros": cost_m,
                                "estimated_cost_usd": round(cost_m / 1_000_000, 6),
                                "validation": val_res,
                            },
                        )
                    )
        except Exception as exc:
            err_msg = str(exc)[:240]
            errors[side] = err_msg
            await queue.put((f"error_{side}", {"message": err_msg}))
        finally:
            await queue.put((f"_end_{side}", None))

    task_a = asyncio.create_task(_pump("a"))
    task_b = asyncio.create_task(_pump("b"))
    finished = 0
    while finished < 2:
        ev, data = await queue.get()
        if ev.startswith("_end_"):
            finished += 1
        else:
            yield _sse(ev, data)
    await asyncio.gather(task_a, task_b)

    async with AsyncSessionLocal() as log_db:
        for side in ("a", "b"):
            es = exec_map[side]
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
                model=str(m.get("model") or es["model"]),
                prompt_tokens=int(m.get("prompt_tokens") or 0),
                completion_tokens=int(m.get("completion_tokens") or 0),
                ttft_ms=int(m.get("ttft_ms") or 0),
                latency_ms=int(m.get("latency_ms") or 0),
                status="error" if err_str else "ok",
                error_message=err_str,
                query_preview=query_for_kb[:280],
                response_preview=str(m.get("text") or "")[:600],
                trace_detail={
                    "side": side,
                    "compare_mode": compare_mode,
                    "prompt_name": p.name,
                    "prompt_version": es["version"],
                    "label": es["label"],
                    "sources": [s["source"] for s in sources_out],
                    "spans": [
                        {
                            "step": 1,
                            "action": "llm_response",
                            "name": f"对比推理 {side.upper()} · {m.get('model') or es['model']} ({es['version']})",
                            "source": "llm",
                            "input": es["rendered_system"][:300],
                            "output": str(m.get("text") or "")[:400],
                            "start_ms": 0,
                            "duration_ms": max(1, int(m.get("latency_ms") or 0)),
                            "meta": f"TTFT {int(m.get('ttft_ms') or 0)}ms · {int(m.get('prompt_tokens') or 0) + int(m.get('completion_tokens') or 0)} tok",
                        }
                    ],
                },
            )
    yield _sse("done", {"prompt_id": prompt_id, "compare_mode": compare_mode})


# ── Prompt -> Eval Dataset Bridge ─────────────────────────────────────────


async def save_prompt_run_to_eval_dataset(
    db: AsyncSession,
    prompt_id: str,
    *,
    user: dict[str, Any],
    payload: dict[str, Any],
) -> dict[str, Any]:
    p = await _get_prompt_row(db, prompt_id)
    assert_can_read_prompt(p, user)

    dataset_id = str(payload.get("dataset_id") or "").strip() or None
    new_name = str(payload.get("new_dataset_name") or "").strip()
    if not dataset_id and not new_name:
        raise BadRequestError("请选择目标评测集或填写新建评测集名称", code="INVALID_DATASET")

    case_input = str(payload.get("query") or "").strip()
    if not case_input:
        raise BadRequestError("用例输入不能为空", code="INVALID_CASE_INPUT")

    case_expected = str(payload.get("expected") or "").strip()
    case_cat = (str(payload.get("category") or "提示词回归").strip() or "提示词回归")[:80]
    context_hint = str(payload.get("context_hint") or "").strip()[:2000]
    kb_ids = normalize_str_list(payload.get("kb_ids"), limit=20, max_len=64)
    tags = normalize_str_list(payload.get("tags") or ["from-prompt"], limit=15, max_len=40)
    if "from-prompt" not in tags:
        tags.append("from-prompt")

    case_id = f"case-{uuid.uuid4().hex[:8]}"
    new_case = {
        "id": case_id,
        "category": case_cat,
        "input": case_input,
        "expected": case_expected,
        "context_hint": context_hint or f"来源提示词：{p.name}",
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
            "created_dataset": False,
            "case_id": case_id,
            "case_count": len(ds.cases),
        }

    ds = EvalDataset(
        id=str(uuid.uuid4()),
        name=new_name[:160],
        description=f"由提示词工作台「{p.name}」沉淀的回归评测集",
        tags=["from-prompt"],
        default_kb_ids=kb_ids or list(p.default_kb_ids or []),
        cases=[new_case],
        created_by=str(user.get("display_name") or user.get("username") or "成员"),
    )
    db.add(ds)
    await db.commit()
    await db.refresh(ds)
    return {
        "dataset_id": ds.id,
        "dataset_name": ds.name,
        "created_dataset": True,
        "case_id": case_id,
        "case_count": 1,
    }
