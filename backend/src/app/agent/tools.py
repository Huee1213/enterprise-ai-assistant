"""Built-in LangChain 1.x async tools (ACL knowledge search, SearXNG web search, live-config summarize, time)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import httpx
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.tools import BaseTool, tool

from app.agent.llm_factory import build_chat_model
from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.services import retrieval_service


def build_builtin_tools(
    cfg: dict[str, Any],
    *,
    allowed_kb_ids: list[str],
    captured_sources: list[dict[str, Any]],
) -> list[BaseTool]:
    tools: list[BaseTool] = []

    if cfg.get("enable_knowledge_search", True):

        @tool("knowledge_search")
        async def knowledge_search(query: str) -> str:
            """在当前用户有权限访问的企业知识库中执行混合检索（向量语义 + 关键词全文 + 重排），返回相关文档片段与来源。"""
            if not allowed_kb_ids:
                return "当前用户没有可检索的知识库，或未选择任何知识库。"
            async with AsyncSessionLocal() as db:
                hits = await retrieval_service.retrieve(
                    db,
                    query=query,
                    allowed_kb_ids=allowed_kb_ids,
                    cfg=cfg,
                )
            if not hits:
                return "知识库中未检索到相关内容。"
            for h in hits:
                captured_sources.append(h)
            parts = []
            for i, h in enumerate(hits, 1):
                parts.append(
                    f"[{i}] 知识库: {h['kb_name']} | 文档: {h['source']} | 相关度: {h['score']}\n{h['content']}"
                )
            return "\n\n".join(parts)

        tools.append(knowledge_search)

    if cfg.get("enable_web_search", True):

        @tool("web_search")
        async def web_search(query: str) -> str:
            """使用企业自托管 SearXNG 搜索引擎检索实时网页信息。"""
            try:
                async with httpx.AsyncClient(timeout=10.0) as client:
                    resp = await client.get(
                        f"{settings.searxng_url.rstrip('/')}/search",
                        params={"q": query, "format": "json", "language": "zh-CN"},
                        headers={"User-Agent": "EnterpriseAI/2.0"},
                    )
                    resp.raise_for_status()
                    results = resp.json().get("results", [])[:5]
                if not results:
                    return "未搜索到相关网页结果。"
                lines = []
                for idx, r in enumerate(results, 1):
                    title = r.get("title", "")
                    url = r.get("url", "")
                    snippet = r.get("content", "")
                    lines.append(f"[{idx}] {title}\nURL: {url}\n摘要: {snippet}")
                return "\n\n".join(lines)
            except Exception as exc:
                return f"网页搜索暂时不可用: {str(exc)[:100]}"

        tools.append(web_search)

    if cfg.get("enable_summarize", True):

        @tool("summarize_text")
        async def summarize_text(text: str) -> str:
            """对较长文本生成简洁的结构化摘要。"""
            try:
                # Uses live runtime config (fixes legacy bug where env settings were hardcoded)
                llm = build_chat_model(cfg, streaming=False)
                resp = await llm.ainvoke(
                    [
                        SystemMessage(content="请用简体中文对以下文本进行简洁、准确的结构化摘要。"),
                        HumanMessage(content=text[:12000]),
                    ]
                )
                return str(resp.content)
            except Exception as exc:
                return f"摘要生成失败: {str(exc)[:100]}"

        tools.append(summarize_text)

    if cfg.get("enable_time_tool", True):

        @tool("get_current_time")
        def get_current_time() -> str:
            """获取服务器当前日期、时间和时区信息。"""
            now = datetime.now().astimezone()
            return now.strftime("%Y-%m-%d %H:%M:%S %Z (UTC%z)")

        tools.append(get_current_time)

    return tools
