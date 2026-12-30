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
    strict_tools = bool(cfg.get("agent_tools_strict"))
    raw_allowed = cfg.get("agent_allowed_tools")
    allowed_set = (
        {str(t).strip() for t in raw_allowed if str(t).strip()}
        if strict_tools and isinstance(raw_allowed, (list, set, tuple))
        else None
    )
    exclude_hitl = bool(cfg.get("exclude_hitl_tools"))
    hitl_set = {str(t).strip() for t in (cfg.get("agent_hitl_tools") or []) if str(t).strip()}

    def _is_enabled(tool_name: str, global_key: str) -> bool:
        if not cfg.get(global_key, True):
            return False
        if allowed_set is not None and tool_name not in allowed_set:
            return False
        return not (exclude_hitl and tool_name in hitl_set)

    if _is_enabled("knowledge_search", "enable_knowledge_search"):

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
                    use_rerank=bool(cfg.get("use_rerank", True)),
                    rrf_k=int(cfg.get("rrf_k") or 60) if cfg.get("rrf_k") else None,
                    cfg=cfg,
                )
            if not hits:
                return "知识库中未检索到相关内容。"
            for h in hits:
                item = dict(h)
                item.setdefault("source_type", "kb")
                captured_sources.append(item)
            parts = []
            for i, h in enumerate(hits, 1):
                parts.append(
                    f"[{i}] 知识库: {h['kb_name']} | 文档: {h['source']} | 相关度: {h['score']}\n{h['content']}"
                )
            return "\n\n".join(parts)

        tools.append(knowledge_search)

    if _is_enabled("web_search", "enable_web_search"):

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
                    title = str(r.get("title") or "").strip()
                    url = str(r.get("url") or "").strip()
                    snippet = str(r.get("content") or "").strip()
                    captured_sources.append(
                        {
                            "source_type": "web",
                            "source": title or url,
                            "title": title,
                            "url": url,
                            "kb_name": "实时联网检索",
                            "chunk_index": idx,
                            "score": round(max(0.5, 1.0 - (idx - 1) * 0.08), 3),
                            "content": snippet,
                            "match_type": "web",
                        }
                    )
                    lines.append(f"[{idx}] {title}\nURL: {url}\n摘要: {snippet}")
                return "\n\n".join(lines)
            except Exception as exc:
                return f"网页搜索暂时不可用: {str(exc)[:100]}"

        tools.append(web_search)

    if _is_enabled("summarize_text", "enable_summarize"):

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

    if _is_enabled("get_current_time", "enable_time_tool"):

        @tool("get_current_time")
        def get_current_time() -> str:
            """获取服务器当前日期、时间和时区信息。"""
            now = datetime.now().astimezone()
            return now.strftime("%Y-%m-%d %H:%M:%S %Z (UTC%z)")

        tools.append(get_current_time)

    return tools
