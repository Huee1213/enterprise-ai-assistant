"""Fine-grained RBAC permissions and grouping constants."""

from __future__ import annotations

PERM_DASHBOARD = "dashboard.view"

PERM_KB_VIEW = "knowledge.view"
PERM_KB_MANAGE = "knowledge.manage"
PERM_KB_UPLOAD = "knowledge.upload"
PERM_KB_DELETE = "knowledge.delete"
PERM_KB_DOWNLOAD = "knowledge.download"

PERM_USER_VIEW = "users.view"
PERM_USER_CREATE = "users.create"
PERM_USER_EDIT = "users.edit"
PERM_USER_DELETE = "users.delete"
PERM_USER_IMPORT = "users.import"
PERM_USER_VIEW_DATA = "users.view_data"

PERM_ADMIN_VIEW = "system.admins.view"
PERM_ADMIN_MANAGE = "system.admins.manage"

PERM_AGENT_CONFIG = "agent.config"
PERM_MCP_MANAGE = "mcp.manage"
PERM_AUDIT_VIEW = "audit.view"
PERM_PROMPTS_MANAGE = "prompts.manage"
PERM_APIKEYS_MANAGE = "apikeys.manage"
PERM_BATCHES_VIEW = "batches.view"
PERM_EVALS_MANAGE = "evals.manage"

ALL_PERMISSIONS: list[str] = [
    PERM_DASHBOARD,
    PERM_KB_VIEW,
    PERM_KB_MANAGE,
    PERM_KB_UPLOAD,
    PERM_KB_DELETE,
    PERM_KB_DOWNLOAD,
    PERM_USER_VIEW,
    PERM_USER_CREATE,
    PERM_USER_EDIT,
    PERM_USER_DELETE,
    PERM_USER_IMPORT,
    PERM_USER_VIEW_DATA,
    PERM_ADMIN_VIEW,
    PERM_ADMIN_MANAGE,
    PERM_AGENT_CONFIG,
    PERM_MCP_MANAGE,
    PERM_AUDIT_VIEW,
    PERM_PROMPTS_MANAGE,
    PERM_APIKEYS_MANAGE,
    PERM_BATCHES_VIEW,
    PERM_EVALS_MANAGE,
]

# Legacy permission aliases mapped cleanly to new RBAC keys
LEGACY_PERM_ALIASES: dict[str, list[str]] = {
    "documents.view": [PERM_KB_VIEW],
    "documents.upload": [PERM_KB_UPLOAD],
    "documents.delete": [PERM_KB_DELETE],
    "documents.download": [PERM_KB_DOWNLOAD],
    "documents.manage": [PERM_KB_MANAGE, PERM_KB_UPLOAD, PERM_KB_DELETE],
    "users.manage": [
        PERM_USER_VIEW,
        PERM_USER_CREATE,
        PERM_USER_EDIT,
        PERM_USER_DELETE,
        PERM_USER_IMPORT,
    ],
}

PERM_GROUPS: list[dict] = [
    {
        "group": "dashboard",
        "label": "总览",
        "perms": [{"key": PERM_DASHBOARD, "label": "查看总览"}],
    },
    {
        "group": "knowledge",
        "label": "知识库",
        "perms": [
            {"key": PERM_KB_VIEW, "label": "查看知识库与文档"},
            {"key": PERM_KB_MANAGE, "label": "管理知识库与权限"},
            {"key": PERM_KB_UPLOAD, "label": "上传文档"},
            {"key": PERM_KB_DELETE, "label": "删除文档"},
            {"key": PERM_KB_DOWNLOAD, "label": "下载原文件"},
        ],
    },
    {
        "group": "users",
        "label": "用户管理",
        "perms": [
            {"key": PERM_USER_VIEW, "label": "查看用户列表"},
            {"key": PERM_USER_CREATE, "label": "创建用户"},
            {"key": PERM_USER_EDIT, "label": "编辑用户"},
            {"key": PERM_USER_DELETE, "label": "删除用户"},
            {"key": PERM_USER_IMPORT, "label": "批量导入"},
            {"key": PERM_USER_VIEW_DATA, "label": "查看用户数据"},
        ],
    },
    {
        "group": "system.admins",
        "label": "管理员管理",
        "perms": [
            {"key": PERM_ADMIN_VIEW, "label": "查看管理员"},
            {"key": PERM_ADMIN_MANAGE, "label": "管理权限"},
        ],
    },
    {
        "group": "agent",
        "label": "智能体配置",
        "perms": [{"key": PERM_AGENT_CONFIG, "label": "管理 Agent 配置"}],
    },
    {
        "group": "mcp",
        "label": "MCP 工具",
        "perms": [{"key": PERM_MCP_MANAGE, "label": "管理 MCP 服务"}],
    },
    {
        "group": "audit",
        "label": "审计与监控",
        "perms": [{"key": PERM_AUDIT_VIEW, "label": "查看审计与监控"}],
    },
    {
        "group": "prompts",
        "label": "提示词工程",
        "perms": [{"key": PERM_PROMPTS_MANAGE, "label": "管理与发布 Prompt 模板"}],
    },
    {
        "group": "apikeys",
        "label": "API 密钥",
        "perms": [{"key": PERM_APIKEYS_MANAGE, "label": "签发与吊销 API 密钥"}],
    },
    {
        "group": "batches",
        "label": "异步任务",
        "perms": [{"key": PERM_BATCHES_VIEW, "label": "查看与重试异步任务"}],
    },
    {
        "group": "evals",
        "label": "评测中心",
        "perms": [{"key": PERM_EVALS_MANAGE, "label": "管理评测集与评测任务"}],
    },
]

PERM_TEMPLATES: list[dict] = [
    {
        "key": "kb_admin",
        "label": "知识库管理员",
        "description": "负责知识库维护、文档上传解析与异步入库监控",
        "permissions": [
            PERM_DASHBOARD,
            PERM_KB_VIEW,
            PERM_KB_MANAGE,
            PERM_KB_UPLOAD,
            PERM_KB_DELETE,
            PERM_KB_DOWNLOAD,
            PERM_BATCHES_VIEW,
        ],
    },
    {
        "key": "ai_engineer",
        "label": "AI 应用工程师",
        "description": "负责智能体编排、提示词工程、MCP 连接器与评测优化",
        "permissions": [
            PERM_DASHBOARD,
            PERM_KB_VIEW,
            PERM_AGENT_CONFIG,
            PERM_MCP_MANAGE,
            PERM_PROMPTS_MANAGE,
            PERM_EVALS_MANAGE,
            PERM_BATCHES_VIEW,
        ],
    },
    {
        "key": "ops_auditor",
        "label": "运维审计员",
        "description": "负责用量追踪、调用链审计、API 密钥治理与数据合规检查",
        "permissions": [
            PERM_DASHBOARD,
            PERM_AUDIT_VIEW,
            PERM_BATCHES_VIEW,
            PERM_APIKEYS_MANAGE,
            PERM_USER_VIEW,
            PERM_USER_VIEW_DATA,
        ],
    },
    {
        "key": "user_admin",
        "label": "成员管理员",
        "description": "负责企业组织成员维护、批量导入与账号生命周期管理",
        "permissions": [
            PERM_DASHBOARD,
            PERM_USER_VIEW,
            PERM_USER_CREATE,
            PERM_USER_EDIT,
            PERM_USER_DELETE,
            PERM_USER_IMPORT,
            PERM_USER_VIEW_DATA,
            PERM_ADMIN_VIEW,
        ],
    },
    {
        "key": "full_admin",
        "label": "全权管理员",
        "description": "拥有全部 21 项系统细粒度管理权限",
        "permissions": list(ALL_PERMISSIONS),
    },
]


def expand_permissions(raw_perms: list[str] | None) -> list[str]:
    if not raw_perms:
        return []
    expanded: set[str] = set()
    for p in raw_perms:
        if p in LEGACY_PERM_ALIASES:
            expanded.update(LEGACY_PERM_ALIASES[p])
        if p in ALL_PERMISSIONS:
            expanded.add(p)
    return sorted(expanded)


def user_has_permission(user_payload: dict, perm: str) -> bool:
    if user_payload.get("role") == "super_admin" or user_payload.get("is_super_admin"):
        return True
    perms = set(expand_permissions(user_payload.get("permissions") or []))
    if perm in perms:
        return True
    # Check if caller asks using a legacy key
    if perm in LEGACY_PERM_ALIASES:
        return any(mapped in perms for mapped in LEGACY_PERM_ALIASES[perm])
    return False
