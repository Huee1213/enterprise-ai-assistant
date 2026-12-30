"""Memory service: long-term normalized fact extraction/deduplication and per-conversation summaries."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from sqlalchemy import delete, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.llm_factory import build_chat_model
from app.models.chat import ConversationSummary, MemoryFact, Message

FACT_MAX_PER_USER = 200
FACT_MAX_LENGTH = 200
SUMMARY_INTERVAL = 6

TRIGGER_KEYWORDS = (
    "我叫", "我是", "我喜欢", "我的名字", "我今年", "我住在", "我的职业",
    "我工作", "我学", "我出生", "我来自", "我负责", "我擅长", "我习惯",
    "我偏好", "我讨厌", "我不喜欢", "记住", "请记住", "以后叫我",
    "我的邮箱", "我的电话", "我的生日",
    "remember", "my name", "i am", "i like", "i work", "i prefer",
    "i live", "i'm", "my favorite", "my email",
)


def _normalize_fact(content: str) -> str:
    s = " ".join((content or "").split()).strip().strip("。.!！？?")
    return s.lower()


def _fact_hash(content: str) -> str:
    return hashlib.sha256(_normalize_fact(content).encode("utf-8")).hexdigest()


def _content_to_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for blk in content:
            if isinstance(blk, str):
                parts.append(blk)
            elif isinstance(blk, dict):
                parts.append(str(blk.get("text") or blk.get("content") or ""))
        return "".join(parts)
    return str(content)


async def add_user_fact(db: AsyncSession, user_id: str, fact: str) -> None:
    fact = (fact or "").strip()[:FACT_MAX_LENGTH]
    if not fact:
        return
    fhash = _fact_hash(fact)
    existing = (
        await db.execute(
            select(MemoryFact).where(
                MemoryFact.user_id == user_id, MemoryFact.normalized_hash == fhash
            )
        )
    ).scalar_one_or_none()
    if existing:
        existing.content = fact
        existing.updated_at = datetime.now(UTC)
        await db.commit()
        return

    db.add(
        MemoryFact(
            user_id=user_id,
            content=fact,
            normalized_hash=fhash,
            updated_at=datetime.now(UTC),
        )
    )
    await db.commit()

    count = (
        await db.execute(
            select(func.count()).select_from(MemoryFact).where(MemoryFact.user_id == user_id)
        )
    ).scalar() or 0
    if count > FACT_MAX_PER_USER:
        excess = count - FACT_MAX_PER_USER
        oldest_ids = (
            await db.execute(
                select(MemoryFact.id)
                .where(MemoryFact.user_id == user_id)
                .order_by(MemoryFact.id.asc())
                .limit(excess)
            )
        ).scalars().all()
        if oldest_ids:
            await db.execute(delete(MemoryFact).where(MemoryFact.id.in_(oldest_ids)))
            await db.commit()


async def build_memory_context(db: AsyncSession, user_id: str, conversation_id: str) -> str:
    facts = (
        await db.execute(
            select(MemoryFact.content)
            .where(MemoryFact.user_id == user_id)
            .order_by(desc(MemoryFact.updated_at))
            .limit(20)
        )
    ).scalars().all()
    summary = (
        await db.execute(
            select(ConversationSummary.summary).where(
                ConversationSummary.conversation_id == conversation_id,
                ConversationSummary.user_id == user_id,
            )
        )
    ).scalar_one_or_none()

    parts: list[str] = []
    if facts:
        parts.append("关于用户的长期记忆:\n" + "\n".join(f"- {f}" for f in reversed(facts)))
    if summary:
        parts.append(f"当前对话历史摘要:\n{summary}")
    return "\n\n".join(parts)


async def get_recent_history(
    db: AsyncSession, conversation_id: str, user_id: str, limit: int = 8
) -> list[dict[str, str]]:
    rows = (
        await db.execute(
            select(Message)
            .where(Message.conversation_id == conversation_id, Message.user_id == user_id)
            .order_by(desc(Message.id))
            .limit(limit)
        )
    ).scalars().all()
    return [{"role": m.role, "content": m.content} for m in reversed(rows)]


async def process_post_turn_memory(
    db: AsyncSession,
    *,
    user_id: str,
    conversation_id: str,
    user_message: str,
    assistant_reply: str,
    cfg: dict[str, Any],
) -> None:
    if not cfg.get("llm_api_key") and cfg.get("llm_provider") != "ollama":
        return

    # 1. Long-term fact extraction (triggered only on personal fact keywords)
    user_lower = (user_message or "").lower()
    if any(kw in user_lower for kw in TRIGGER_KEYWORDS):
        try:
            llm = build_chat_model(cfg, streaming=False)
            resp = await llm.ainvoke(
                [
                    SystemMessage(content="你是一个信息提取助手，从对话中提取关于用户的稳定事实。"),
                    HumanMessage(
                        content=(
                            "从下面对话中提取关于用户的事实信息（姓名/职业/偏好/联系方式等），"
                            "用一句话自然概括，不要任何前缀；如无稳定信息只输出'无'。\n\n"
                            f"用户: {user_message}\n助手: {assistant_reply}"
                        )
                    ),
                ]
            )
            fact = _content_to_text(resp.content).strip().strip("\"'")
            for pfx in ("事实:", "事实：", "用户:", "用户："):
                if fact.startswith(pfx):
                    fact = fact[len(pfx) :].strip()
            if fact and fact != "无" and len(fact) >= 3:
                await add_user_fact(db, user_id, fact)
        except Exception:
            pass

    # 2. Periodic conversation summary (every SUMMARY_INTERVAL messages)
    try:
        msg_count = (
            await db.execute(
                select(func.count())
                .select_from(Message)
                .where(Message.conversation_id == conversation_id, Message.user_id == user_id)
            )
        ).scalar() or 0
        if msg_count >= SUMMARY_INTERVAL and msg_count % SUMMARY_INTERVAL == 0:
            recent = await get_recent_history(db, conversation_id, user_id, limit=12)
            transcript = "\n".join(f"{r['role']}: {r['content'][:300]}" for r in recent)
            llm = build_chat_model(cfg, streaming=False)
            resp = await llm.ainvoke(
                [
                    SystemMessage(content="请用 2-4 句话简洁总结以下对话的核心议题与结论。"),
                    HumanMessage(content=transcript),
                ]
            )
            summary_text = _content_to_text(resp.content).strip()
            if summary_text:
                existing = (
                    await db.execute(
                        select(ConversationSummary).where(
                            ConversationSummary.conversation_id == conversation_id
                        )
                    )
                ).scalar_one_or_none()
                if existing:
                    existing.summary = summary_text
                    existing.updated_at = datetime.now(UTC)
                else:
                    db.add(
                        ConversationSummary(
                            user_id=user_id,
                            conversation_id=conversation_id,
                            summary=summary_text,
                        )
                    )
                await db.commit()
    except Exception:
        pass


async def generate_conversation_summary_now(
    db: AsyncSession,
    *,
    user_id: str,
    conversation_id: str,
    cfg: dict[str, Any],
) -> dict[str, Any]:
    """Generate or refresh a conversation summary immediately (LLM or rule-based fallback)."""
    recent = await get_recent_history(db, conversation_id, user_id, limit=20)
    if not recent:
        return {"conversation_id": conversation_id, "summary": "", "updated_at": ""}

    summary_text = ""
    has_live_llm = bool(str(cfg.get("llm_api_key") or "").strip()) or (
        str(cfg.get("llm_provider") or "").lower() == "ollama"
    )
    if has_live_llm:
        try:
            transcript = "\n".join(f"{r['role']}: {r['content'][:350]}" for r in recent)
            llm = build_chat_model(cfg, streaming=False)
            resp = await llm.ainvoke(
                [
                    SystemMessage(content="请用 2-4 句话简洁总结以下对话的核心议题、关键结论与待办事项。"),
                    HumanMessage(content=transcript),
                ]
            )
            summary_text = _content_to_text(resp.content).strip()
        except Exception:
            summary_text = ""

    if not summary_text:
        user_turns = [r["content"].strip().replace("\n", " ") for r in recent if r["role"] == "user"]
        assistant_turns = [
            r["content"].strip().replace("\n", " ") for r in recent if r["role"] == "assistant"
        ]
        head_topic = user_turns[0][:80] if user_turns else ""
        tail_topic = user_turns[-1][:80] if len(user_turns) > 1 else ""
        last_reply = assistant_turns[-1][:140] if assistant_turns else ""
        parts = [f"本对话共包含 {len(recent)} 条近期消息。"]
        if head_topic:
            parts.append(f"起始议题：「{head_topic}」。")
        if tail_topic and tail_topic != head_topic:
            parts.append(f"最新提问：「{tail_topic}」。")
        if last_reply:
            parts.append(f"最新结论摘要：{last_reply}...")
        summary_text = "".join(parts)

    now = datetime.now(UTC)
    existing = (
        await db.execute(
            select(ConversationSummary).where(
                ConversationSummary.conversation_id == conversation_id,
                ConversationSummary.user_id == user_id,
            )
        )
    ).scalar_one_or_none()
    if existing:
        existing.summary = summary_text
        existing.updated_at = now
        row = existing
    else:
        row = ConversationSummary(
            user_id=user_id,
            conversation_id=conversation_id,
            summary=summary_text,
            updated_at=now,
        )
        db.add(row)
    await db.commit()
    await db.refresh(row)
    return {
        "id": row.id,
        "conversation_id": conversation_id,
        "summary": row.summary,
        "updated_at": row.updated_at.isoformat() if row.updated_at else now.isoformat(),
    }

