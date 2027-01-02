"""API Key scope registry, preset templates, IP/CIDR checks, and default-deny route policies."""

from __future__ import annotations

import ipaddress
from typing import Any

from fastapi import Request

from app.core.config import settings
from app.core.exceptions import BadRequestError, ForbiddenError

PERSONAL_MAX_ACTIVE_KEYS = 5
PERSONAL_MAX_RPM = 60
EXPIRING_SOON_DAYS = 7

API_SCOPE_REGISTRY: list[dict[str, Any]] = [
    {
        "key": "chat:stream",
        "group": "chat",
        "group_label": "对话与推理",
        "label": "流式问答与推理",
        "description": "调用 /chat/stream、/chat/simple、/openai/chat/completions 与标题/附件辅助接口",
        "risk": "medium",
        "personal_allowed": True,
    },
    {
        "key": "chat:read",
        "group": "chat",
        "group_label": "对话与推理",
        "label": "读取对话与画布",
        "description": "查询会话列表、历史消息、文件夹与协作画布内容",
        "risk": "low",
        "personal_allowed": True,
    },
    {
        "key": "chat:write",
        "group": "chat",
        "group_label": "对话与推理",
        "label": "管理对话与画布",
        "description": "创建、重命名、归档或删除会话、文件夹与画布版本",
        "risk": "medium",
        "personal_allowed": True,
    },
    {
        "key": "knowledge:read",
        "group": "knowledge",
        "group_label": "知识库检索",
        "label": "只读知识库与检索",
        "description": "查看授权知识库与文档元数据、下载原文件及执行混合检索测试",
        "risk": "low",
        "personal_allowed": True,
    },
    {
        "key": "knowledge:write",
        "group": "knowledge",
        "group_label": "知识库检索",
        "label": "写入知识库与文档",
        "description": "创建/编辑知识库、上传或删除文档以及将画布保存至知识库",
        "risk": "high",
        "personal_allowed": False,
    },
    {
        "key": "prompts:read",
        "group": "prompts",
        "group_label": "提示词与智能体",
        "label": "读取提示词模板",
        "description": "浏览提示词中心列表与模板版本详情",
        "risk": "low",
        "personal_allowed": True,
    },
    {
        "key": "prompts:run",
        "group": "prompts",
        "group_label": "提示词与智能体",
        "label": "运行提示词调试",
        "description": "调用提示词 Playground 与双模型对比流式推理接口",
        "risk": "medium",
        "personal_allowed": True,
    },
    {
        "key": "prompts:write",
        "group": "prompts",
        "group_label": "提示词与智能体",
        "label": "编辑与发布提示词",
        "description": "新建、更新、生成、优化、发布或删除提示词模板",
        "risk": "high",
        "personal_allowed": False,
    },
    {
        "key": "agents:read",
        "group": "agents",
        "group_label": "提示词与智能体",
        "label": "读取智能体配置",
        "description": "获取企业智能体列表与 OpenAI 兼容模型目录（agent:<id>）",
        "risk": "low",
        "personal_allowed": True,
    },
    {
        "key": "evals:read",
        "group": "evals",
        "group_label": "评测与任务",
        "label": "读取评测与异步任务",
        "description": "查看评测集、评测报告及异步任务队列状态与日志",
        "risk": "low",
        "personal_allowed": False,
    },
    {
        "key": "evals:write",
        "group": "evals",
        "group_label": "评测与任务",
        "label": "执行评测与任务控制",
        "description": "创建评测集、发起/取消评测以及重试或清理异步任务",
        "risk": "high",
        "personal_allowed": False,
    },
    {
        "key": "audit:read",
        "group": "audit",
        "group_label": "观测与审计",
        "label": "读取审计与用量遥测",
        "description": "查询总览指标、Token 用量报表、调用链追踪与审计日志",
        "risk": "high",
        "personal_allowed": False,
    },
]

ALL_API_SCOPES: set[str] = {item["key"] for item in API_SCOPE_REGISTRY}
PERSONAL_ALLOWED_SCOPES: set[str] = {
    item["key"] for item in API_SCOPE_REGISTRY if item["personal_allowed"]
}

API_KEY_PRESETS: list[dict[str, Any]] = [
    {
        "key": "qa_bot",
        "label": "外部问答机器人",
        "description": "适用于 OA、飞书/钉钉机器人接入知识库问答",
        "scopes": ["chat:stream", "knowledge:read", "agents:read"],
        "recommended_rpm": 60,
        "personal_allowed": True,
    },
    {
        "key": "openai_sdk",
        "label": "OpenAI SDK 直连",
        "description": "通过标准 OpenAI 客户端调用模型与企业智能体",
        "scopes": ["chat:stream", "agents:read"],
        "recommended_rpm": 60,
        "personal_allowed": True,
    },
    {
        "key": "prompt_app",
        "label": "提示词应用集成",
        "description": "读取并流式调用已发布的提示词模板",
        "scopes": ["prompts:read", "prompts:run", "knowledge:read"],
        "recommended_rpm": 60,
        "personal_allowed": True,
    },
    {
        "key": "kb_sync",
        "label": "知识库同步管道",
        "description": "适用于 ETL / 文档同步脚本批量入库与检索核验",
        "scopes": ["knowledge:read", "knowledge:write", "evals:read"],
        "recommended_rpm": 120,
        "personal_allowed": False,
    },
    {
        "key": "telemetry_readonly",
        "label": "监控审计采集",
        "description": "只读拉取用量报表、调用链追踪与异步任务状态",
        "scopes": ["audit:read", "evals:read"],
        "recommended_rpm": 120,
        "personal_allowed": False,
    },
    {
        "key": "full_dev",
        "label": "全业务联调",
        "description": "包含全部 12 项业务作用域（仍严格隔离安全与管理面）",
        "scopes": [item["key"] for item in API_SCOPE_REGISTRY],
        "recommended_rpm": 240,
        "personal_allowed": False,
    },
]


def _prefix_match(path: str, prefix: str) -> bool:
    return path == prefix or path.startswith(prefix + "/")


def validate_scopes(scopes: list[str] | None, *, personal_only: bool = False) -> list[str]:
    if not scopes:
        raise BadRequestError("请至少选择一个权限范围（Scope）", code="API_KEY_INVALID_SCOPES")
    deduped: list[str] = []
    seen: set[str] = set()
    for raw in scopes:
        sc = str(raw or "").strip()
        if not sc or sc in seen:
            continue
        if sc not in ALL_API_SCOPES:
            raise BadRequestError(f"不支持的权限范围: {sc}", code="API_KEY_INVALID_SCOPES")
        if personal_only and sc not in PERSONAL_ALLOWED_SCOPES:
            raise ForbiddenError(
                f"个人自助密钥不允许申请高权限范围: {sc}",
                code="API_KEY_SCOPE_NOT_ALLOWED",
            )
        seen.add(sc)
        deduped.append(sc)
    if not deduped:
        raise BadRequestError("请至少选择一个有效的权限范围（Scope）", code="API_KEY_INVALID_SCOPES")
    return deduped


def validate_ip_rules(rules: list[str] | None) -> list[str]:
    if not rules:
        return []
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in rules:
        entry = str(raw or "").strip()
        if not entry or entry in seen:
            continue
        try:
            net = ipaddress.ip_network(entry, strict=False)
        except ValueError as exc:
            raise BadRequestError(
                f"无效的 IP 或 CIDR 规则: {entry}",
                code="API_KEY_INVALID_IP_RULE",
            ) from exc
        norm = str(net.network_address) if (
            (net.version == 4 and net.prefixlen == 32)
            or (net.version == 6 and net.prefixlen == 128)
        ) else str(net)
        if norm not in seen:
            seen.add(norm)
            cleaned.append(norm)
    return cleaned


def _valid_ip(value: str) -> str:
    try:
        return str(ipaddress.ip_address(value.strip()))
    except ValueError:
        return ""


def extract_client_ip(request: Request) -> str:
    """Resolve client IP without trusting client-supplied left-most X-Forwarded-For entries.

    Proxies append to X-Forwarded-For, so only the entry placed by the Nth trusted proxy
    (counted from the right) is reliable.
    """
    peer = request.client.host if request.client and request.client.host else ""
    if settings.trust_proxy_headers:
        hops = max(1, settings.trusted_proxy_count)
        fwd = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
        if len(fwd) >= hops:
            ip = _valid_ip(fwd[-hops])
            if ip:
                return ip
        ip = _valid_ip(request.headers.get("x-real-ip", ""))
        if ip:
            return ip
    return peer


def ip_matches_allowlist(client_ip: str, rules: list[str] | None) -> bool:
    if not rules:
        return True
    if not client_ip:
        return False
    try:
        addr = ipaddress.ip_address(client_ip.strip())
    except ValueError:
        return False
    mapped = getattr(addr, "ipv4_mapped", None)
    if mapped is not None:
        addr = mapped
    for raw in rules:
        try:
            net = ipaddress.ip_network(str(raw).strip(), strict=False)
        except ValueError:
            continue
        if addr.version == net.version and addr in net:
            return True
    return False


def resolve_route_policy(method: str, path: str) -> tuple[str, list[str]]:
    """Return (decision, required_scopes) for API Key requests.

    decision values:
    - "allow": permitted for any valid active API Key (e.g. GET /api/v1/auth/me)
    - "hard_blocked": always forbidden for API Keys regardless of owner role/scopes
    - "require_all": API Key must possess all listed scopes
    - "require_any": API Key must possess at least one listed scope
    - "deny_default": unmatched route, denied by default
    """
    m = (method or "GET").upper()
    p = (path or "/").rstrip("/") or "/"

    # Always-allowed identity & health checks
    if m == "GET" and p in ("/api/v1/auth/me", "/api/v1/health"):
        return ("allow", [])

    # Hard-blocked security & control-plane routes
    if (
        _prefix_match(p, "/api/v1/api-keys")
        or _prefix_match(p, "/api/v1/users")
        or _prefix_match(p, "/api/v1/workspaces")
        or _prefix_match(p, "/api/v1/agent/config")
        or _prefix_match(p, "/api/v1/mcp")
        or _prefix_match(p, "/api/v1/auth")
    ):
        return ("hard_blocked", [])

    # Agent profile writes are control-plane operations
    if _prefix_match(p, "/api/v1/agents") and m != "GET":
        return ("hard_blocked", [])

    # OpenAI compatible gateway
    if p == "/api/v1/openai/chat/completions" and m == "POST":
        return ("require_all", ["chat:stream"])
    if p == "/api/v1/openai/models" and m == "GET":
        return ("require_any", ["agents:read", "chat:stream"])

    # Chat, folders, and artifacts
    if (
        p in ("/api/v1/chat/stream", "/api/v1/chat/simple", "/api/v1/chat/title", "/api/v1/chat/suggestions")
        or _prefix_match(p, "/api/v1/chat/attachments")
    ):
        return ("require_all", ["chat:stream"])

    if _prefix_match(p, "/api/v1/artifacts") and p.endswith("/save-to-kb") and m == "POST":
        return ("require_all", ["chat:write", "knowledge:write"])

    if _prefix_match(p, "/api/v1/chat/messages") and p.endswith("/to-eval") and m == "POST":
        return ("require_all", ["chat:read", "evals:write"])

    if m == "GET" and (
        p in ("/api/v1/chat/search", "/api/v1/chat/meta", "/api/v1/chat/memories")
        or _prefix_match(p, "/api/v1/chat/conversations")
        or _prefix_match(p, "/api/v1/folders")
        or _prefix_match(p, "/api/v1/artifacts")
    ):
        return ("require_all", ["chat:read"])

    if (
        _prefix_match(p, "/api/v1/chat")
        or _prefix_match(p, "/api/v1/folders")
        or _prefix_match(p, "/api/v1/artifacts")
    ):
        return ("require_all", ["chat:write"])

    # Knowledge bases & RAG
    if _prefix_match(p, "/api/v1/knowledge"):
        if p == "/api/v1/knowledge/storage/cleanup-orphans":
            return ("hard_blocked", [])
        if p == "/api/v1/knowledge/retrieve-to-eval" and m == "POST":
            return ("require_all", ["knowledge:read", "evals:write"])
        if m == "GET" or p in (
            "/api/v1/knowledge/retrieve-test",
            "/api/v1/knowledge/chunk-preview",
        ):
            return ("require_all", ["knowledge:read"])
        return ("require_all", ["knowledge:write"])

    # Prompts
    if _prefix_match(p, "/api/v1/prompts"):
        if m == "GET":
            return ("require_all", ["prompts:read"])
        if m == "POST" and p.endswith("/render"):
            return ("require_all", ["prompts:read"])
        if m == "POST" and p.endswith("/to-eval"):
            return ("require_all", ["prompts:read", "evals:write"])
        if m == "POST" and (p.endswith("/playground/stream") or p.endswith("/compare/stream")):
            return ("require_all", ["prompts:run"])
        return ("require_all", ["prompts:write"])

    # Agent profiles (read-only)
    if _prefix_match(p, "/api/v1/agents") and m == "GET":
        return ("require_all", ["agents:read"])

    # Evals & background jobs
    if _prefix_match(p, "/api/v1/evals") or _prefix_match(p, "/api/v1/jobs"):
        if m == "GET":
            return ("require_all", ["evals:read"])
        return ("require_all", ["evals:write"])

    # Audit & telemetry
    if _prefix_match(p, "/api/v1/audit") and m == "GET":
        return ("require_all", ["audit:read"])

    return ("deny_default", [])


def check_api_key_scopes(granted: list[str], decision: str, required: list[str]) -> bool:
    if decision == "allow":
        return True
    if decision in ("hard_blocked", "deny_default"):
        return False
    granted_set = set(granted or [])
    if decision == "require_any":
        return any(sc in granted_set for sc in required)
    if decision == "require_all":
        return all(sc in granted_set for sc in required)
    return False
