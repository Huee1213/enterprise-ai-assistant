---
name: public-preview
description: 按需启动 enterprise-ai-assistant 全栈 Docker Compose 服务并通过 Cloudflare Tunnel 映射到公网，或查看、关闭当前公网预览隧道。
---
# Public Preview (Cloudflare Tunnel)

当用户要求“启动项目并映射到公网”“查看公网地址/状态”“关闭公网隧道”或“停止预览服务”时，统一调用 [scripts/public-preview.sh](../../../scripts/public-preview.sh)。

## 常用命令

```bash
# 完整启动（缺失时生成随机密钥 -> 构建启动 Compose -> 启动隧道 -> 校验本地与公网 /health）
./scripts/public-preview.sh up

# 跳过镜像构建启动（幂等复用已在运行的 Quick Tunnel）
./scripts/public-preview.sh up --no-build

# 强制重建 Quick Tunnel（会更换域名）
./scripts/public-preview.sh up --no-build --recreate-tunnel

# 使用 Cloudflare Named Tunnel（仅从外部环境变量注入，切勿写入仓库）
CLOUDFLARE_TUNNEL_TOKEN=... ./scripts/public-preview.sh up --no-build

# 仅生成缺失的 .env 与 searxng/settings.yml
./scripts/public-preview.sh init-config

# 查看当前公网地址 / 容器与健康状态
./scripts/public-preview.sh url
./scripts/public-preview.sh status

# 仅关闭公网隧道（保留 6 个应用容器）
./scripts/public-preview.sh tunnel-down

# 关闭隧道与 Compose 栈（保留数据卷）
./scripts/public-preview.sh down
```

## 关键约束

1. **禁止在验证阶段登录 `admin`**：`Workspace.sso_conflict_enabled` 默认开启，调用 `/api/v1/auth/login` 会导致用户首次登录触发 `409 SESSION_CONFLICT`。验证公网入口时仅检查 `GET /`（HTTP 200 HTML）和 `GET /health`。
2. **禁止提交敏感信息与隔离宿主环境变量**：切勿提交 `.env`、`searxng/settings.yml` 或 `CLOUDFLARE_TUNNEL_TOKEN`；未由用户提供真实密钥时保持 `LLM_API_KEY` 留空（本地 FastEmbed `local/BAAI/bge-small-en-v1.5` 默认就绪）。若宿主 Shell 已预先导出 `LLM_API_KEY`（如云端代理占位变量），`docker compose` 会优先继承并覆盖 `.env` 中的留空值，启动时须通过 `env -u LLM_API_KEY ./scripts/public-preview.sh up` 清除该变量。
3. **返回结果要求**：暴露 Quick Tunnel 后，创建 `UserFacing: true` 的 `.url.json` 链接卡片，并向用户简洁汇报：
   - 公网访问地址与 `/health` 状态
   - 容器运行状态
   - 默认管理员账号 `admin` / 初始密码 `Admin@123`（工号 `ADM-000001`），提醒首次登录后立即改密，并说明如需完整 LLM 对话可在**系统设置**中配置 API Key
   - 说明 `trycloudflare.com` 为临时隧道，重建容器后会更换域名；长期公网使用建议配合 Named Tunnel 与 Cloudflare Access
