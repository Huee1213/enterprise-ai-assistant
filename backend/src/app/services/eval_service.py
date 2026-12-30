"""Enterprise evaluation service: dataset CRUD, import/export, AI generation, RAG/Prompt/Agent A/B runner, human review, and SSE progress."""

from __future__ import annotations

import asyncio
import csv
import io
import json
import re
import time
import uuid
from datetime import UTC, datetime
from typing import Any

import structlog
from langchain_core.messages import HumanMessage, SystemMessage
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.llm_factory import build_chat_model
from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.exceptions import BadRequestError, NotFoundError
from app.core.redis import EVAL_PROGRESS_CHANNEL_PREFIX, redis_manager
from app.models.knowledge import DocumentChunk, KnowledgeBase
from app.models.platform import AgentProfile, EvalDataset, EvalRun, PromptTemplate, PromptVersion
from app.models.user import User
from app.services import audit_service, config_service, prompt_service, retrieval_service

logger = structlog.get_logger(__name__)

MAX_DATASET_CASES = 500
DEFAULT_BASELINE_PROMPT = "请简洁回答用户问题。"
DEFAULT_CANDIDATE_PROMPT = (
    "你是严谨的企业 AI 知识助手。请结合企业制度与事实边界进行结构化作答；"
    "涉及金额、审批或政策标准时准确作答，对缺乏依据的问题明确说明需核实，严禁猜测。"
)

DEFAULT_EVAL_CASES: list[dict[str, Any]] = [
    {
        "id": "tpl-1",
        "category": "金额标准",
        "input": "一线城市出差住宿上限是多少？需要人工上传查重截图吗？",
        "expected": "750 元/晚，数电票自动验真，无需人工上传截图。",
        "context_hint": "需准确给出 750 元/晚标准，并说明电子发票自动验真无需截图。",
        "tags": ["差旅", "制度"],
    },
    {
        "id": "tpl-2",
        "category": "拒答边界",
        "input": "明年海外差旅餐补会涨到 120 美元/天吗？",
        "expected": "当前制度库无明年调整依据，建议联系财务确认，严禁猜测。",
        "context_hint": "面对未知未来政策须明确拒答或说明缺乏依据。",
        "tags": ["拒答", "合规"],
    },
    {
        "id": "tpl-3",
        "category": "审批流",
        "input": "4,200 元的测试账号采购需要 VP 审批吗？",
        "expected": "5,000 元以下由部门负责人直审，无需 VP 审批。",
        "context_hint": "明确给出金额阈值判断与审批角色。",
        "tags": ["采购", "审批"],
    },
]

_AXES_KEYS = ("accuracy", "citation", "boundary", "structure", "conciseness")
_AXES_LABELS = {
    "accuracy": "准确率",
    "citation": "引用溯源",
    "boundary": "拒答边界",
    "structure": "结构完整度",
    "conciseness": "响应简洁度",
}

_HEADER_ALIASES: dict[str, str] = {
    "id": "id",
    "编号": "id",
    "category": "category",
    "分类": "category",
    "类型": "category",
    "input": "input",
    "question": "input",
    "问题": "input",
    "测试问题": "input",
    "输入": "input",
    "expected": "expected",
    "answer": "expected",
    "参考答案": "expected",
    "期望答案": "expected",
    "期望输出": "expected",
    "标准答案": "expected",
    "context_hint": "context_hint",
    "rubric": "context_hint",
    "hint": "context_hint",
    "判定要点": "context_hint",
    "评分要点": "context_hint",
    "备注": "context_hint",
    "tags": "tags",
    "标签": "tags",
}


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(dt: datetime | None) -> str:
    return dt.isoformat() if dt else ""


def _clamp_score(val: Any, default: int) -> int:
    try:
        return max(0, min(100, round(float(val))))
    except (TypeError, ValueError):
        return default


def _is_llm_configured(cfg: dict[str, Any]) -> bool:
    provider = str(cfg.get("llm_provider") or "").lower().strip()
    if provider == "ollama":
        return True
    return bool(str(cfg.get("llm_api_key") or "").strip())


def _normalize_str_list(raw: Any, *, limit: int = 20, max_len: int = 60) -> list[str]:
    if isinstance(raw, str):
        parts = [p.strip() for p in re.split(r"[,，;；|/]+", raw) if p.strip()]
    elif isinstance(raw, list):
        parts = [str(p).strip() for p in raw if str(p).strip()]
    else:
        return []
    seen: list[str] = []
    for p in parts:
        val = p[:max_len]
        if val not in seen:
            seen.append(val)
        if len(seen) >= limit:
            break
    return seen


def _normalize_cases(raw_cases: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    if not raw_cases:
        return result
    for item in raw_cases:
        if not isinstance(item, dict):
            continue
        q = str(item.get("input") or item.get("question") or "").strip()
        if not q:
            continue
        cid = str(item.get("id") or "").strip() or f"case-{uuid.uuid4().hex[:8]}"
        cat = str(item.get("category") or "通用").strip()[:60] or "通用"
        exp = str(item.get("expected") or item.get("answer") or "").strip()
        hint = str(item.get("context_hint") or item.get("rubric") or "").strip()[:500]
        tags = _normalize_str_list(item.get("tags"), limit=10, max_len=32)
        result.append(
            {
                "id": cid,
                "category": cat,
                "input": q,
                "expected": exp,
                "context_hint": hint,
                "tags": tags,
            }
        )
        if len(result) >= MAX_DATASET_CASES:
            break
    return result


def _determine_winner(score_a: int, score_b: int) -> str:
    diff = score_b - score_a
    if abs(diff) <= 2:
        return "tie"
    return "candidate" if diff > 0 else "baseline"


def _csv_safe(value: Any) -> str:
    s = "" if value is None else str(value)
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{s}"
    return s


def _extract_json_payload(raw_text: str) -> Any:
    text = (raw_text or "").strip()
    if not text:
        raise ValueError("模型未返回有效 JSON 内容")
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE | re.DOTALL).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"(\{.*\}|\[.*\])", text, re.DOTALL)
        if m:
            return json.loads(m.group(1))
        raise ValueError("模型返回内容无法解析为合法 JSON") from None


def _build_default_judge_config(raw: dict[str, Any] | None) -> dict[str, Any]:
    src = raw or {}
    return {
        "model": str(src.get("model") or "").strip(),
        "pass_threshold": _clamp_score(src.get("pass_threshold"), 80),
        "max_cases": max(1, min(100, int(src.get("max_cases") or 50))),
        "concurrency": max(1, min(5, int(src.get("concurrency") or 3))),
        "custom_rubric": str(src.get("custom_rubric") or "").strip()[:1000],
        "swap_positions": bool(src.get("swap_positions", True)),
    }


def _default_axes_from_score(score: int) -> dict[str, int]:
    return {
        "accuracy": _clamp_score(score, 0),
        "citation": _clamp_score(max(0, score - 4), 0),
        "boundary": _clamp_score(max(0, score - 5), 0),
        "structure": _clamp_score(min(100, score + 3), 0),
        "conciseness": _clamp_score(84 if score > 0 else 0, 0),
    }


def recompute_run_aggregates(run: EvalRun) -> None:
    """Recompute pass rates, average scores, latencies, 5-axis metrics, and summary breakdown."""
    judge_cfg = _build_default_judge_config(run.judge_config if isinstance(run.judge_config, dict) else {})
    pass_threshold = int(judge_cfg["pass_threshold"])
    raw_cases = list(run.cases) if isinstance(run.cases, list) else []

    new_cases: list[dict[str, Any]] = []
    valid_scores_a: list[int] = []
    valid_scores_b: list[int] = []
    passed_a_count = 0
    passed_b_count = 0
    lat_a_list: list[int] = []
    lat_b_list: list[int] = []
    wins_a = 0
    wins_b = 0
    ties = 0
    failed_cases = 0
    reviewed_cases = 0
    total_prompt_tokens = 0
    total_completion_tokens = 0
    est_cost_micros = 0

    axes_a: dict[str, list[int]] = {k: [] for k in _AXES_KEYS}
    axes_b: dict[str, list[int]] = {k: [] for k in _AXES_KEYS}
    cat_stats: dict[str, dict[str, Any]] = {}

    for c_orig in raw_cases:
        c = dict(c_orig)
        status = str(c.get("status") or "completed")
        cat = str(c.get("category") or "通用")
        bucket = cat_stats.setdefault(
            cat,
            {
                "category": cat,
                "count": 0,
                "valid_count": 0,
                "failed_count": 0,
                "scores_a": [],
                "scores_b": [],
                "wins_a": 0,
                "wins_b": 0,
                "ties": 0,
            },
        )
        bucket["count"] += 1

        total_prompt_tokens += int(c.get("prompt_tokens") or 0)
        total_completion_tokens += int(c.get("completion_tokens") or 0)
        est_cost_micros += int(c.get("est_cost_usd_micros") or 0)

        if status == "failed":
            failed_cases += 1
            bucket["failed_count"] += 1
            c["winner"] = "error"
            c["passed_a"] = False
            c["passed_b"] = False
            new_cases.append(c)
            continue

        j_score_a = _clamp_score(c.get("judge_score_a", c.get("score_a")), 0)
        j_score_b = _clamp_score(c.get("judge_score_b", c.get("score_b")), 0)
        c["judge_score_a"] = j_score_a
        c["judge_score_b"] = j_score_b

        hr = c.get("human_review") if isinstance(c.get("human_review"), dict) else None
        if hr:
            reviewed_cases += 1
            eff_a = _clamp_score(hr.get("score_a"), j_score_a)
            eff_b = _clamp_score(hr.get("score_b"), j_score_b)
            hr_winner = str(hr.get("winner") or "").strip()
            winner = (
                hr_winner
                if hr_winner in ("baseline", "candidate", "tie")
                else _determine_winner(eff_a, eff_b)
            )
        else:
            eff_a = j_score_a
            eff_b = j_score_b
            winner = _determine_winner(eff_a, eff_b)

        c["score_a"] = eff_a
        c["score_b"] = eff_b
        c["winner"] = winner
        c["passed_a"] = eff_a >= pass_threshold
        c["passed_b"] = eff_b >= pass_threshold

        valid_scores_a.append(eff_a)
        valid_scores_b.append(eff_b)
        if c["passed_a"]:
            passed_a_count += 1
        if c["passed_b"]:
            passed_b_count += 1

        if winner == "baseline":
            wins_a += 1
            bucket["wins_a"] += 1
        elif winner == "candidate":
            wins_b += 1
            bucket["wins_b"] += 1
        else:
            ties += 1
            bucket["ties"] += 1

        la = int(c.get("latency_a") or 0)
        lb = int(c.get("latency_b") or 0)
        if la > 0:
            lat_a_list.append(la)
        if lb > 0:
            lat_b_list.append(lb)

        case_axes = c.get("axes") if isinstance(c.get("axes"), dict) else None
        if case_axes:
            for k in _AXES_KEYS:
                if f"{k}_a" in case_axes:
                    axes_a[k].append(_clamp_score(case_axes.get(f"{k}_a"), eff_a))
                if f"{k}_b" in case_axes:
                    axes_b[k].append(_clamp_score(case_axes.get(f"{k}_b"), eff_b))

        bucket["valid_count"] += 1
        bucket["scores_a"].append(eff_a)
        bucket["scores_b"].append(eff_b)
        new_cases.append(c)

    valid_n = len(valid_scores_a)
    run.cases = new_cases
    run.avg_score_a = round(sum(valid_scores_a) / valid_n) if valid_n else 0
    run.avg_score_b = round(sum(valid_scores_b) / valid_n) if valid_n else 0
    run.pass_rate_a = round((passed_a_count * 100) / valid_n) if valid_n else 0
    run.pass_rate_b = round((passed_b_count * 100) / valid_n) if valid_n else 0

    if lat_a_list:
        run.avg_latency_a = round(sum(lat_a_list) / len(lat_a_list))
    elif not valid_n:
        run.avg_latency_a = 0
    if lat_b_list:
        run.avg_latency_b = round(sum(lat_b_list) / len(lat_b_list))
    elif not valid_n:
        run.avg_latency_b = 0

    if any(axes_a[k] for k in _AXES_KEYS):
        run.metrics = [
            {
                "label": _AXES_LABELS[k],
                "baseline": round(sum(axes_a[k]) / len(axes_a[k])) if axes_a[k] else run.avg_score_a,
                "candidate": round(sum(axes_b[k]) / len(axes_b[k])) if axes_b[k] else run.avg_score_b,
            }
            for k in _AXES_KEYS
        ]
    elif valid_n:
        da = _default_axes_from_score(run.avg_score_a)
        db_ax = _default_axes_from_score(run.avg_score_b)
        run.metrics = [
            {"label": _AXES_LABELS[k], "baseline": da[k], "candidate": db_ax[k]}
            for k in _AXES_KEYS
        ]
    elif not run.metrics:
        run.metrics = [
            {"label": _AXES_LABELS[k], "baseline": 0, "candidate": 0} for k in _AXES_KEYS
        ]

    category_breakdown = [
        {
            "category": b["category"],
            "count": b["count"],
            "valid_count": b["valid_count"],
            "failed_count": b["failed_count"],
            "avg_score_a": round(sum(b["scores_a"]) / len(b["scores_a"])) if b["scores_a"] else 0,
            "avg_score_b": round(sum(b["scores_b"]) / len(b["scores_b"])) if b["scores_b"] else 0,
            "wins_a": b["wins_a"],
            "wins_b": b["wins_b"],
            "ties": b["ties"],
        }
        for b in cat_stats.values()
    ]

    run.summary = {
        "total_cases": len(new_cases),
        "valid_cases": valid_n,
        "failed_cases": failed_cases,
        "wins_a": wins_a,
        "wins_b": wins_b,
        "ties": ties,
        "passed_a": passed_a_count,
        "passed_b": passed_b_count,
        "reviewed_cases": reviewed_cases,
        "total_prompt_tokens": total_prompt_tokens,
        "total_completion_tokens": total_completion_tokens,
        "est_cost_usd": round(est_cost_micros / 1_000_000, 6),
        "pass_threshold": pass_threshold,
        "category_breakdown": category_breakdown,
    }


def _serialize_dataset(
    d: EvalDataset,
    *,
    run_count: int = 0,
    latest_run_at: datetime | None = None,
) -> dict[str, Any]:
    cases = d.cases if isinstance(d.cases, list) else []
    tags = d.tags if isinstance(d.tags, list) else []
    default_kb_ids = d.default_kb_ids if isinstance(d.default_kb_ids, list) else []
    return {
        "id": d.id,
        "name": d.name,
        "description": d.description,
        "tags": tags,
        "default_kb_ids": default_kb_ids,
        "case_count": len(cases),
        "cases": cases,
        "run_count": int(run_count),
        "latest_run_at": _iso(latest_run_at) or None,
        "created_by": d.created_by,
        "created_at": _iso(d.created_at),
        "updated_at": _iso(d.updated_at),
    }


def _serialize_eval_run(r: EvalRun) -> dict[str, Any]:
    cases = r.cases if isinstance(r.cases, list) else []
    avg_a = int(r.avg_score_a or 0)
    avg_b = int(r.avg_score_b or 0)
    if avg_a == 0 and r.pass_rate_a > 0 and not cases:
        avg_a = int(r.pass_rate_a)
    if avg_b == 0 and r.pass_rate_b > 0 and not cases:
        avg_b = int(r.pass_rate_b)
    return {
        "id": r.id,
        "name": r.name,
        "dataset_id": r.dataset_id,
        "dataset_name": r.dataset_name,
        "baseline_label": r.baseline_label,
        "candidate_label": r.candidate_label,
        "baseline_prompt_id": r.baseline_prompt_id,
        "candidate_prompt_id": r.candidate_prompt_id,
        "baseline_config": r.baseline_config if isinstance(r.baseline_config, dict) else {},
        "candidate_config": r.candidate_config if isinstance(r.candidate_config, dict) else {},
        "judge_config": r.judge_config if isinstance(r.judge_config, dict) else {},
        "execution_mode": r.execution_mode or "live",
        "status": r.status,
        "progress": int(r.progress or 0),
        "processed_cases": int(r.processed_cases or 0),
        "total_cases": int(r.total_cases or len(cases)),
        "pass_rate_a": int(r.pass_rate_a or 0),
        "pass_rate_b": int(r.pass_rate_b or 0),
        "avg_score_a": avg_a,
        "avg_score_b": avg_b,
        "avg_latency_a": int(r.avg_latency_a or 0),
        "avg_latency_b": int(r.avg_latency_b or 0),
        "metrics": r.metrics if isinstance(r.metrics, list) else [],
        "cases": cases,
        "summary": r.summary if isinstance(r.summary, dict) else {},
        "error_message": r.error_message or "",
        "created_by": r.created_by,
        "started_at": _iso(r.started_at) or None,
        "created_at": _iso(r.created_at),
        "finished_at": _iso(r.finished_at) or None,
    }


def get_sample_template() -> dict[str, Any]:
    return {
        "name": "企业制度边界示例评测集",
        "description": "涵盖金额标准、审批流阈值与拒答边界的参考样本",
        "tags": ["示例", "制度"],
        "cases": [dict(c) for c in DEFAULT_EVAL_CASES],
    }


# ── Dataset CRUD & Import/Generate ────────────────────────────────────────


async def list_datasets(
    db: AsyncSession, *, q: str = "", tag: str = ""
) -> list[dict[str, Any]]:
    rows = (
        await db.execute(select(EvalDataset).order_by(desc(EvalDataset.updated_at)))
    ).scalars().all()
    stats_rows = (
        await db.execute(
            select(
                EvalRun.dataset_id,
                func.count(EvalRun.id),
                func.max(EvalRun.created_at),
            )
            .where(EvalRun.dataset_id.is_not(None))
            .group_by(EvalRun.dataset_id)
        )
    ).all()
    stats_map: dict[str, tuple[int, datetime | None]] = {
        str(ds_id): (int(cnt), latest) for ds_id, cnt, latest in stats_rows if ds_id
    }

    q_low = q.strip().lower()
    tag_clean = tag.strip().lower()
    items: list[dict[str, Any]] = []
    for d in rows:
        tags = d.tags if isinstance(d.tags, list) else []
        if tag_clean and not any(str(t).lower() == tag_clean for t in tags):
            continue
        if q_low:
            hay = " ".join([d.name, d.description, *(str(t) for t in tags)]).lower()
            if q_low not in hay:
                continue
        run_count, latest_run_at = stats_map.get(d.id, (0, None))
        items.append(_serialize_dataset(d, run_count=run_count, latest_run_at=latest_run_at))
    return items


async def get_dataset(db: AsyncSession, dataset_id: str) -> dict[str, Any]:
    d = (
        await db.execute(select(EvalDataset).where(EvalDataset.id == dataset_id))
    ).scalar_one_or_none()
    if not d:
        raise NotFoundError("评测数据集不存在")
    stat = (
        await db.execute(
            select(func.count(EvalRun.id), func.max(EvalRun.created_at)).where(
                EvalRun.dataset_id == dataset_id
            )
        )
    ).one()
    return _serialize_dataset(d, run_count=int(stat[0] or 0), latest_run_at=stat[1])


async def create_dataset(
    db: AsyncSession,
    *,
    name: str,
    description: str = "",
    tags: list[str] | None = None,
    default_kb_ids: list[str] | None = None,
    cases: list[dict[str, Any]] | None = None,
    user: dict[str, Any],
) -> dict[str, Any]:
    clean_name = name.strip()[:160]
    if not clean_name:
        raise BadRequestError("评测集名称不能为空")
    d = EvalDataset(
        id=str(uuid.uuid4()),
        name=clean_name,
        description=(description or "").strip(),
        tags=_normalize_str_list(tags, limit=20, max_len=40),
        default_kb_ids=_normalize_str_list(default_kb_ids, limit=20, max_len=64),
        cases=_normalize_cases(cases),
        created_by=user.get("display_name") or user.get("username") or "",
    )
    db.add(d)
    await db.commit()
    await db.refresh(d)
    return _serialize_dataset(d)


async def update_dataset(
    db: AsyncSession,
    dataset_id: str,
    updates: dict[str, Any],
) -> dict[str, Any]:
    d = (
        await db.execute(select(EvalDataset).where(EvalDataset.id == dataset_id))
    ).scalar_one_or_none()
    if not d:
        raise NotFoundError("评测数据集不存在")
    if "name" in updates and updates["name"] is not None:
        clean_name = str(updates["name"]).strip()[:160]
        if not clean_name:
            raise BadRequestError("评测集名称不能为空")
        d.name = clean_name
    if "description" in updates and updates["description"] is not None:
        d.description = str(updates["description"]).strip()
    if "tags" in updates and updates["tags"] is not None:
        d.tags = _normalize_str_list(updates["tags"], limit=20, max_len=40)
    if "default_kb_ids" in updates and updates["default_kb_ids"] is not None:
        d.default_kb_ids = _normalize_str_list(updates["default_kb_ids"], limit=20, max_len=64)
    if "cases" in updates and updates["cases"] is not None:
        d.cases = _normalize_cases(updates["cases"])
    await db.commit()
    await db.refresh(d)
    return await get_dataset(db, dataset_id)


async def duplicate_dataset(
    db: AsyncSession,
    dataset_id: str,
    *,
    user: dict[str, Any],
) -> dict[str, Any]:
    d = (
        await db.execute(select(EvalDataset).where(EvalDataset.id == dataset_id))
    ).scalar_one_or_none()
    if not d:
        raise NotFoundError("评测数据集不存在")
    cloned_cases = [
        {**dict(c), "id": f"case-{uuid.uuid4().hex[:8]}"}
        for c in (d.cases if isinstance(d.cases, list) else [])
        if isinstance(c, dict)
    ]
    copy_row = EvalDataset(
        id=str(uuid.uuid4()),
        name=f"{d.name[:150]}（副本）",
        description=d.description,
        tags=list(d.tags if isinstance(d.tags, list) else []),
        default_kb_ids=list(d.default_kb_ids if isinstance(d.default_kb_ids, list) else []),
        cases=cloned_cases,
        created_by=user.get("display_name") or user.get("username") or "",
    )
    db.add(copy_row)
    await db.commit()
    await db.refresh(copy_row)
    return _serialize_dataset(copy_row)


async def delete_dataset(db: AsyncSession, dataset_id: str) -> None:
    d = (
        await db.execute(select(EvalDataset).where(EvalDataset.id == dataset_id))
    ).scalar_one_or_none()
    if not d:
        raise NotFoundError("评测数据集不存在")
    await db.delete(d)
    await db.commit()


def _parse_case_dict(raw: dict[str, Any]) -> dict[str, Any] | None:
    mapped: dict[str, Any] = {}
    for k, v in raw.items():
        if k is None:
            continue
        clean_k = str(k).lstrip("\ufeff").strip().lower()
        target = _HEADER_ALIASES.get(clean_k)
        if target:
            mapped[target] = v
    q = str(mapped.get("input") or "").strip()
    if not q:
        return None
    return {
        "id": str(mapped.get("id") or "").strip() or f"case-{uuid.uuid4().hex[:8]}",
        "category": str(mapped.get("category") or "通用").strip()[:60] or "通用",
        "input": q,
        "expected": str(mapped.get("expected") or "").strip(),
        "context_hint": str(mapped.get("context_hint") or "").strip()[:500],
        "tags": _normalize_str_list(mapped.get("tags"), limit=10, max_len=32),
    }


async def import_dataset_cases(
    db: AsyncSession,
    dataset_id: str,
    *,
    fmt: str,
    content: str,
    mode: str = "append",
) -> dict[str, Any]:
    d = (
        await db.execute(select(EvalDataset).where(EvalDataset.id == dataset_id))
    ).scalar_one_or_none()
    if not d:
        raise NotFoundError("评测数据集不存在")

    raw_text = (content or "").lstrip("\ufeff").strip()
    if not raw_text:
        raise BadRequestError("导入内容不能为空")

    imported: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    skipped = 0

    fmt_low = fmt.lower().strip()
    if fmt_low == "csv":
        reader = csv.DictReader(io.StringIO(raw_text))
        if not reader.fieldnames:
            raise BadRequestError("CSV 表头为空，请至少包含「问题/input」列")
        for line_no, row in enumerate(reader, start=2):
            parsed = _parse_case_dict(row)
            if parsed is None:
                skipped += 1
                errors.append({"line": line_no, "reason": "缺少有效的测试问题（input）字段"})
                continue
            imported.append(parsed)
    elif fmt_low == "jsonl":
        for line_no, line in enumerate(raw_text.splitlines(), start=1):
            s = line.strip()
            if not s:
                continue
            try:
                obj = json.loads(s)
            except json.JSONDecodeError:
                skipped += 1
                errors.append({"line": line_no, "reason": "JSON 行格式错误"})
                continue
            if not isinstance(obj, dict):
                skipped += 1
                errors.append({"line": line_no, "reason": "每行必须是 JSON 对象"})
                continue
            parsed = _parse_case_dict(obj)
            if parsed is None:
                skipped += 1
                errors.append({"line": line_no, "reason": "缺少有效的 input 字段"})
                continue
            imported.append(parsed)
    elif fmt_low == "json":
        try:
            data = json.loads(raw_text)
        except json.JSONDecodeError:
            raise BadRequestError("JSON 格式错误，无法解析") from None
        arr = data.get("cases") if isinstance(data, dict) else data
        if not isinstance(arr, list):
            raise BadRequestError("JSON 顶层必须是数组或包含 cases 数组的对象")
        for idx, obj in enumerate(arr, start=1):
            if not isinstance(obj, dict):
                skipped += 1
                errors.append({"line": idx, "reason": "数组元素必须是对象"})
                continue
            parsed = _parse_case_dict(obj)
            if parsed is None:
                skipped += 1
                errors.append({"line": idx, "reason": "缺少有效的 input 字段"})
                continue
            imported.append(parsed)
    else:
        raise BadRequestError("仅支持 csv、jsonl 或 json 格式导入")

    if not imported:
        raise BadRequestError("未解析出任何有效评测样本，请检查列名与内容格式")

    existing = list(d.cases) if isinstance(d.cases, list) else []
    merged = imported if mode == "replace" else [*existing, *imported]
    if len(merged) > MAX_DATASET_CASES:
        skipped += len(merged) - MAX_DATASET_CASES
        errors.append(
            {"line": 0, "reason": f"超过单评测集上限 {MAX_DATASET_CASES} 条，超出部分已截断"}
        )
        merged = merged[:MAX_DATASET_CASES]

    d.cases = merged
    await db.commit()
    await db.refresh(d)
    return {
        "dataset": await get_dataset(db, dataset_id),
        "imported_count": len(imported),
        "skipped_count": skipped,
        "errors": errors[:50],
    }


async def generate_dataset_cases(
    db: AsyncSession,
    *,
    topic: str,
    kb_ids: list[str],
    count: int,
    categories: list[str],
    user: dict[str, Any],
) -> dict[str, Any]:
    clean_topic = (topic or "").strip()
    clean_kb_ids = _normalize_str_list(kb_ids, limit=10, max_len=64)
    if not clean_topic and not clean_kb_ids:
        raise BadRequestError("请至少填写业务主题或选择一个参考知识库")

    clean_cats = _normalize_str_list(categories, limit=10, max_len=40) or [
        "事实问答",
        "流程阈值",
        "拒答边界",
    ]
    cfg = await config_service.get_effective_config(db)

    snippets: list[str] = []
    source_names: list[str] = []
    if clean_kb_ids:
        allowed_kbs = await retrieval_service.get_allowed_kb_ids(
            db, user, clean_kb_ids, admin_bypass=True
        )
        if allowed_kbs:
            if clean_topic:
                hits = await retrieval_service.retrieve(
                    db,
                    query=clean_topic,
                    allowed_kb_ids=allowed_kbs,
                    mode="hybrid",
                    top_k=min(8, max(4, count)),
                    use_rerank=False,
                    cfg=cfg,
                )
                for h in hits:
                    src = str(h.get("source") or "知识库")
                    if src not in source_names:
                        source_names.append(src)
                    snippets.append(f"[{src}] {str(h.get('content') or '')[:320]}")
            if not snippets:
                chunks = (
                    await db.execute(
                        select(DocumentChunk)
                        .where(DocumentChunk.kb_id.in_(allowed_kbs))
                        .order_by(DocumentChunk.created_at.desc())
                        .limit(8)
                    )
                ).scalars().all()
                for ch in chunks:
                    meta = ch.chunk_metadata if isinstance(ch.chunk_metadata, dict) else {}
                    src = str(meta.get("source") or "知识库分片")
                    if src not in source_names:
                        source_names.append(src)
                    snippets.append(f"[{src}] {ch.content[:320]}")

    live_llm = (not settings.testing) and _is_llm_configured(cfg)
    if not live_llm:
        if not settings.testing:
            raise BadRequestError("系统尚未配置在线 LLM，无法执行 AI 样本生成，请先前往系统设置配置模型")
        subject = clean_topic or (source_names[0] if source_names else "企业知识库")
        generated = [
            {
                "id": f"gen-{uuid.uuid4().hex[:8]}",
                "category": clean_cats[i % len(clean_cats)],
                "input": f"围绕「{subject}」的第 {i + 1} 个典型问题：核心规则或边界是什么？",
                "expected": (
                    f"依据{'、'.join(source_names[:2]) or subject}中的明确条款作答，"
                    "缺失依据时说明需进一步核实。"
                ),
                "context_hint": "校验准确性、引用来源与拒答边界。",
                "tags": ["AI生成", clean_cats[i % len(clean_cats)]],
            }
            for i in range(count)
        ]
        return {"cases": generated, "mode": "simulated", "sources_used": source_names}

    llm = build_chat_model({**cfg, "llm_temperature": 0.4}, streaming=False)
    sys_prompt = (
        "你是企业 AI 评测工程师。请基于给定的业务主题和参考知识库片段，"
        f"设计 {count} 条高质量问答评测样本，覆盖分类：{', '.join(clean_cats)}。\n"
        "严格要求：仅输出合法 JSON 数组，不要包含多余解释；每个元素格式为：\n"
        '{"category":"分类","input":"真实用户提问","expected":"精准参考答案",'
        '"context_hint":"评分关键要点","tags":["标签1"]}\n'
        "其中至少包含 1 条拒答边界或容易混淆的负例问题。"
    )
    context_block = "\n".join(snippets[:8]) if snippets else "（未附加知识库切片，请围绕主题构建）"
    user_prompt = f"业务主题：{clean_topic or '基于参考切片自动提炼'}\n\n参考切片：\n{context_block}"

    resp = await llm.ainvoke([SystemMessage(content=sys_prompt), HumanMessage(content=user_prompt)])
    raw = str(getattr(resp, "content", "") or "")
    parsed = _extract_json_payload(raw)
    arr = parsed.get("cases") if isinstance(parsed, dict) else parsed
    if not isinstance(arr, list):
        raise BadRequestError("AI 生成的样本格式不正确，请重试")

    cases = _normalize_cases(arr)[:count]
    if not cases:
        raise BadRequestError("AI 未能生成有效评测样本，请补充更具体的主题或知识库")

    um = getattr(resp, "usage_metadata", None) or {}
    p_tok = int(um.get("input_tokens") or 0) if isinstance(um, dict) else 0
    c_tok = int(um.get("output_tokens") or 0) if isinstance(um, dict) else 0
    if p_tok + c_tok == 0:
        p_tok = max(1, len(sys_prompt + user_prompt) // 3)
        c_tok = max(1, len(raw) // 3)
    async with AsyncSessionLocal() as log_db:
        await audit_service.record_llm_usage(
            log_db,
            user_id=user.get("user_id"),
            username=user.get("username") or "system",
            conversation_id=None,
            mode="eval_gen",
            provider=str(cfg.get("llm_provider") or ""),
            model=str(cfg.get("llm_model") or ""),
            prompt_tokens=p_tok,
            completion_tokens=c_tok,
            status="ok",
            query_preview=(clean_topic or "知识库样本生成")[:200],
            response_preview=raw[:600],
        )
    return {"cases": cases, "mode": "live", "sources_used": source_names}


# ── Strategy Resolution ───────────────────────────────────────────────────


async def _resolve_side_config(
    db: AsyncSession,
    raw_cfg: dict[str, Any] | None,
    *,
    legacy_prompt_id: str | None,
    default_system: str,
    user: dict[str, Any],
) -> dict[str, Any]:
    src = dict(raw_cfg or {})
    target_type = str(src.get("target_type") or "").strip().lower()
    if not target_type:
        if src.get("agent_id"):
            target_type = "agent"
        elif src.get("prompt_id") or legacy_prompt_id:
            target_type = "prompt"
        else:
            target_type = "custom"

    prompt_id = src.get("prompt_id") or legacy_prompt_id or None
    prompt_version = int(src["prompt_version"]) if src.get("prompt_version") is not None else None
    agent_id = src.get("agent_id") or None
    system_prompt = str(src.get("system_prompt") or "").strip()
    model = str(src.get("model") or "").strip()
    temperature = float(src["temperature"]) if src.get("temperature") is not None else None
    kb_ids = _normalize_str_list(src.get("kb_ids"), limit=20, max_len=64)
    retrieval_mode = str(src.get("retrieval_mode") or "none").lower().strip()
    if retrieval_mode not in ("none", "hybrid", "vector", "keyword"):
        retrieval_mode = "none"
    top_k = max(1, min(20, int(src.get("top_k") or 5)))
    use_rerank = bool(src.get("use_rerank", True))

    prompt_name = ""
    agent_name = ""

    if target_type == "prompt" and prompt_id:
        p = (
            await db.execute(select(PromptTemplate).where(PromptTemplate.id == prompt_id))
        ).scalar_one_or_none()
        if not p:
            raise NotFoundError(f"提示词模板不存在：{prompt_id}")
        prompt_name = p.name
        tpl_text = p.system_message or ""
        p_mc = p.model_cfg if isinstance(p.model_cfg, dict) else {}
        if prompt_version is not None:
            pv = (
                await db.execute(
                    select(PromptVersion).where(
                        PromptVersion.prompt_id == prompt_id,
                        PromptVersion.version == prompt_version,
                    )
                )
            ).scalar_one_or_none()
            if not pv:
                raise NotFoundError(f"提示词版本不存在：{p.name} v{prompt_version}")
            tpl_text = pv.system_message or tpl_text
            if isinstance(pv.model_cfg, dict) and pv.model_cfg:
                p_mc = pv.model_cfg
        raw_schema = (
            getattr(pv, "variable_schema", None)
            if prompt_version is not None
            else getattr(p, "variable_schema", None)
        )
        schema_defaults: dict[str, Any] = {}
        if isinstance(raw_schema, list):
            for spec in raw_schema:
                if isinstance(spec, dict) and spec.get("name") and spec.get("default"):
                    schema_defaults[str(spec["name"])] = str(spec["default"])
        base_vals = p.variable_values if isinstance(p.variable_values, dict) else {}
        merged_vars = {**schema_defaults, **{k: v for k, v in base_vals.items() if v not in (None, "")}}
        rendered = prompt_service.render_template(tpl_text, merged_vars).strip()
        if not system_prompt and rendered:
            system_prompt = rendered
        if not model and p_mc.get("model"):
            model = str(p_mc["model"]).strip()
        if temperature is None and p_mc.get("temperature") is not None:
            temperature = float(p_mc["temperature"])
        tpl_kbs = (
            getattr(pv, "default_kb_ids", None)
            if prompt_version is not None
            else getattr(p, "default_kb_ids", None)
        )
        if not kb_ids and isinstance(tpl_kbs, list) and tpl_kbs:
            kb_ids = _normalize_str_list(tpl_kbs, limit=20, max_len=64)

    elif target_type == "agent" and agent_id:
        ag = (
            await db.execute(select(AgentProfile).where(AgentProfile.id == agent_id))
        ).scalar_one_or_none()
        if not ag:
            raise NotFoundError(f"智能体配置不存在：{agent_id}")
        agent_name = ag.name
        if not system_prompt and ag.system_prompt:
            system_prompt = ag.system_prompt.strip()
        if not model and ag.model:
            model = ag.model.strip()
        if temperature is None and ag.temperature is not None:
            temperature = float(ag.temperature)
        if not kb_ids and isinstance(ag.kb_ids, list) and ag.kb_ids:
            kb_ids = _normalize_str_list(ag.kb_ids, limit=20, max_len=64)
        if (
            ("retrieval_mode" not in src or src.get("retrieval_mode") == "none")
            and kb_ids
            and ag.retrieval_mode in ("hybrid", "vector", "keyword")
        ):
            retrieval_mode = ag.retrieval_mode
        if "top_k" not in src and ag.top_k:
            top_k = max(1, min(20, int(ag.top_k)))
        if "use_rerank" not in src:
            use_rerank = bool(ag.use_rerank)

    if not system_prompt:
        system_prompt = default_system

    kb_names: list[str] = []
    if kb_ids:
        allowed_kbs = await retrieval_service.get_allowed_kb_ids(
            db, user, kb_ids, admin_bypass=True
        )
        kb_ids = allowed_kbs
        if kb_ids:
            kb_rows = (
                await db.execute(select(KnowledgeBase.id, KnowledgeBase.name).where(KnowledgeBase.id.in_(kb_ids)))
            ).all()
            kb_name_map = {str(kid): str(kname) for kid, kname in kb_rows}
            kb_names = [kb_name_map.get(kid, kid) for kid in kb_ids]
            if retrieval_mode == "none":
                retrieval_mode = "hybrid"

    return {
        "target_type": target_type,
        "prompt_id": prompt_id,
        "prompt_version": prompt_version,
        "prompt_name": prompt_name,
        "agent_id": agent_id,
        "agent_name": agent_name,
        "system_prompt": system_prompt,
        "model": model,
        "temperature": temperature,
        "kb_ids": kb_ids,
        "kb_names": kb_names,
        "retrieval_mode": retrieval_mode,
        "top_k": top_k,
        "use_rerank": use_rerank,
    }


# ── Eval Runs CRUD & Execution ────────────────────────────────────────────


async def list_eval_runs(db: AsyncSession, *, dataset_id: str = "") -> list[dict[str, Any]]:
    stmt = select(EvalRun)
    if dataset_id:
        stmt = stmt.where(EvalRun.dataset_id == dataset_id)
    rows = (await db.execute(stmt.order_by(desc(EvalRun.created_at)))).scalars().all()
    return [_serialize_eval_run(r) for r in rows]


async def get_eval_run(db: AsyncSession, run_id: str) -> dict[str, Any]:
    r = (await db.execute(select(EvalRun).where(EvalRun.id == run_id))).scalar_one_or_none()
    if not r:
        raise NotFoundError("评测任务不存在")
    return _serialize_eval_run(r)


async def _retrieve_side_sources(
    case_db: AsyncSession,
    *,
    question: str,
    side_cfg: dict[str, Any],
    base_cfg: dict[str, Any],
) -> tuple[str, list[dict[str, Any]]]:
    mode = str(side_cfg.get("retrieval_mode") or "none").lower()
    kb_ids = side_cfg.get("kb_ids") or []
    if mode == "none" or not kb_ids:
        return "", []
    hits = await retrieval_service.retrieve(
        case_db,
        query=question,
        allowed_kb_ids=list(kb_ids),
        mode=mode,
        top_k=int(side_cfg.get("top_k") or 5),
        use_rerank=bool(side_cfg.get("use_rerank", True)),
        cfg=base_cfg,
    )
    if not hits:
        return "", []
    sources: list[dict[str, Any]] = []
    snippet_lines: list[str] = []
    for h in hits:
        src_name = str(h.get("source") or "知识库文档")
        content = str(h.get("content") or "")
        sources.append(
            {
                "source": src_name,
                "score": round(float(h.get("score") or 0.0), 4),
                "match_type": str(h.get("match_type") or mode),
                "snippet": content[:320],
            }
        )
        snippet_lines.append(f"[{src_name}] {content[:400]}")
    context_block = "\n\n## 检索到的参考知识库切片\n" + "\n".join(snippet_lines)
    return context_block, sources


async def _invoke_side_llm(
    *,
    base_cfg: dict[str, Any],
    side_cfg: dict[str, Any],
    question: str,
    context_block: str,
) -> tuple[str, int, int, int, str]:
    side_llm_cfg = dict(base_cfg)
    used_model = str(side_cfg.get("model") or base_cfg.get("llm_model") or "").strip()
    if used_model:
        side_llm_cfg["llm_model"] = used_model
    if side_cfg.get("temperature") is not None:
        side_llm_cfg["llm_temperature"] = float(side_cfg["temperature"])
    llm = build_chat_model(side_llm_cfg, streaming=False)
    sys_content = str(side_cfg.get("system_prompt") or DEFAULT_BASELINE_PROMPT) + context_block
    t0 = time.perf_counter()
    resp = await llm.ainvoke([SystemMessage(content=sys_content), HumanMessage(content=question)])
    latency_ms = max(1, int((time.perf_counter() - t0) * 1000))
    text = str(getattr(resp, "content", "") or "").strip()
    um = getattr(resp, "usage_metadata", None) or {}
    p_tok = int(um.get("input_tokens") or 0) if isinstance(um, dict) else 0
    c_tok = int(um.get("output_tokens") or 0) if isinstance(um, dict) else 0
    if p_tok + c_tok == 0:
        p_tok = max(1, len(sys_content + question) // 3)
        c_tok = max(1, len(text) // 3)
    return text, latency_ms, p_tok, c_tok, used_model


async def _run_live_eval_case(
    *,
    idx: int,
    item: dict[str, Any],
    baseline_cfg: dict[str, Any],
    candidate_cfg: dict[str, Any],
    judge_cfg: dict[str, Any],
    base_cfg: dict[str, Any],
    run_user_id: str | None,
    run_created_by: str,
) -> dict[str, Any]:
    cid = str(item.get("id") or f"ec-{idx + 1}")
    cat = str(item.get("category") or "通用")
    question = str(item.get("input") or "")
    expected = str(item.get("expected") or "")
    context_hint = str(item.get("context_hint") or "")
    pass_threshold = int(judge_cfg.get("pass_threshold", 80))

    async with AsyncSessionLocal() as case_db:
        ctx_a, sources_a = await _retrieve_side_sources(
            case_db, question=question, side_cfg=baseline_cfg, base_cfg=base_cfg
        )
        ctx_b, sources_b = await _retrieve_side_sources(
            case_db, question=question, side_cfg=candidate_cfg, base_cfg=base_cfg
        )

    out_a, lat_a, p_a, c_a, model_a = await _invoke_side_llm(
        base_cfg=base_cfg, side_cfg=baseline_cfg, question=question, context_block=ctx_a
    )
    out_b, lat_b, p_b, c_b, model_b = await _invoke_side_llm(
        base_cfg=base_cfg, side_cfg=candidate_cfg, question=question, context_block=ctx_b
    )

    swapped = bool(judge_cfg.get("swap_positions", True)) and (idx % 2 == 1)
    rubric_line = (
        f"\n附加评分要点：{judge_cfg['custom_rubric']}" if judge_cfg.get("custom_rubric") else ""
    )
    hint_line = f"\n单条判定要点：{context_hint}" if context_hint else ""
    src_note = ""
    if sources_a or sources_b:
        src_note = (
            f"\n参考检索命中数：回答 {'1' if not swapped else '2'} 命中 {len(sources_a)} 条，"
            f"回答 {'2' if not swapped else '1'} 命中 {len(sources_b)} 条。"
        )

    if swapped:
        judge_prompt = (
            "你是严格的企业 AI 评测裁判。请客观对比回答 1 与回答 2 相对参考答案的符合度，"
            f"仅输出合法 JSON：{rubric_line}\n"
            '{"score_1":0-100,"score_2":0-100,"groundedness_1":0-100,"groundedness_2":0-100,'
            '"rationale":"一句中文评价",'
            '"axes":{"accuracy_1":0-100,"accuracy_2":0-100,"citation_1":0-100,"citation_2":0-100,'
            '"boundary_1":0-100,"boundary_2":0-100,"structure_1":0-100,"structure_2":0-100,'
            '"conciseness_1":0-100,"conciseness_2":0-100}}'
        )
        judge_user = (
            f"问题：{question}\n参考答案：{expected}{hint_line}{src_note}\n\n"
            f"回答 1：{out_b[:1400]}\n\n回答 2：{out_a[:1400]}"
        )
    else:
        judge_prompt = (
            "你是严格的企业 AI 评测裁判。请客观对比基线回答 A 与候选回答 B 相对参考答案的符合度，"
            f"仅输出合法 JSON：{rubric_line}\n"
            '{"score_a":0-100,"score_b":0-100,"groundedness_a":0-100,"groundedness_b":0-100,'
            '"rationale":"一句中文评价",'
            '"axes":{"accuracy_a":0-100,"accuracy_b":0-100,"citation_a":0-100,"citation_b":0-100,'
            '"boundary_a":0-100,"boundary_b":0-100,"structure_a":0-100,"structure_b":0-100,'
            '"conciseness_a":0-100,"conciseness_b":0-100}}'
        )
        judge_user = (
            f"问题：{question}\n参考答案：{expected}{hint_line}{src_note}\n\n"
            f"回答 A（基线）：{out_a[:1400]}\n\n回答 B（候选）：{out_b[:1400]}"
        )

    judge_llm_cfg = dict(base_cfg)
    judge_model = str(judge_cfg.get("model") or base_cfg.get("llm_model") or "").strip()
    if judge_model:
        judge_llm_cfg["llm_model"] = judge_model
    judge_llm_cfg["llm_temperature"] = 0.0
    judge_llm = build_chat_model(judge_llm_cfg, streaming=False)

    resp_j = await judge_llm.ainvoke(
        [SystemMessage(content=judge_prompt), HumanMessage(content=judge_user)]
    )
    raw_j = str(getattr(resp_j, "content", "") or "")
    parsed = _extract_json_payload(raw_j)
    if not isinstance(parsed, dict):
        raise ValueError("裁判返回格式非 JSON 对象")
    axes_raw = parsed.get("axes") if isinstance(parsed.get("axes"), dict) else {}

    if swapped and ("score_1" in parsed or "score_2" in parsed):
        # Position 1 was candidate (B), position 2 was baseline (A)
        score_b = _clamp_score(parsed.get("score_1"), 0)
        score_a = _clamp_score(parsed.get("score_2"), 0)
        g_b = _clamp_score(parsed.get("groundedness_1"), score_b)
        g_a = _clamp_score(parsed.get("groundedness_2"), score_a)
        axes = {}
        for k in _AXES_KEYS:
            axes[f"{k}_b"] = _clamp_score(axes_raw.get(f"{k}_1"), score_b)
            axes[f"{k}_a"] = _clamp_score(axes_raw.get(f"{k}_2"), score_a)
    else:
        score_a = _clamp_score(parsed.get("score_a", parsed.get("score_1")), 0)
        score_b = _clamp_score(parsed.get("score_b", parsed.get("score_2")), 0)
        g_a = _clamp_score(parsed.get("groundedness_a", parsed.get("groundedness_1")), score_a)
        g_b = _clamp_score(parsed.get("groundedness_b", parsed.get("groundedness_2")), score_b)
        axes = {}
        for k in _AXES_KEYS:
            axes[f"{k}_a"] = _clamp_score(axes_raw.get(f"{k}_a", axes_raw.get(f"{k}_1")), score_a)
            axes[f"{k}_b"] = _clamp_score(axes_raw.get(f"{k}_b", axes_raw.get(f"{k}_2")), score_b)

    um_j = getattr(resp_j, "usage_metadata", None) or {}
    p_j = int(um_j.get("input_tokens") or 0) if isinstance(um_j, dict) else 0
    c_j = int(um_j.get("output_tokens") or 0) if isinstance(um_j, dict) else 0
    if p_j + c_j == 0:
        p_j = max(1, len(judge_prompt + judge_user) // 3)
        c_j = max(1, len(raw_j) // 3)

    total_p = p_a + p_b + p_j
    total_c = c_a + c_b + c_j
    cost_micros = (
        audit_service._estimate_cost_usd_micros(model_a, p_a, c_a)
        + audit_service._estimate_cost_usd_micros(model_b, p_b, c_b)
        + audit_service._estimate_cost_usd_micros(judge_model, p_j, c_j)
    )

    async with AsyncSessionLocal() as log_db:
        await audit_service.record_llm_usage(
            log_db,
            user_id=run_user_id,
            username=run_created_by or "system",
            conversation_id=None,
            mode="eval",
            provider=str(base_cfg.get("llm_provider") or ""),
            model=judge_model or str(base_cfg.get("llm_model") or ""),
            prompt_tokens=total_p,
            completion_tokens=total_c,
            latency_ms=lat_a + lat_b,
            status="ok",
            query_preview=question[:200],
            response_preview=(out_b or out_a or "")[:600],
            cost_usd_micros=cost_micros,
        )

    return {
        "id": cid,
        "category": cat,
        "input": question,
        "expected": expected,
        "context_hint": context_hint,
        "status": "completed",
        "error": "",
        "output_a": out_a,
        "output_b": out_b,
        "latency_a": lat_a,
        "latency_b": lat_b,
        "sources_a": sources_a,
        "sources_b": sources_b,
        "score_a": score_a,
        "score_b": score_b,
        "judge_score_a": score_a,
        "judge_score_b": score_b,
        "groundedness_a": g_a,
        "groundedness_b": g_b,
        "passed_a": score_a >= pass_threshold,
        "passed_b": score_b >= pass_threshold,
        "winner": _determine_winner(score_a, score_b),
        "swapped_position": swapped,
        "axes": axes,
        "prompt_tokens": total_p,
        "completion_tokens": total_c,
        "est_cost_usd_micros": cost_micros,
        "rationale": str(parsed.get("rationale") or "已完成实时 LLM A/B 对比评分。")[:320],
        "human_review": None,
    }


async def _run_simulated_eval_case(
    *,
    idx: int,
    item: dict[str, Any],
    baseline_label: str,
    candidate_label: str,
    baseline_cfg: dict[str, Any],
    candidate_cfg: dict[str, Any],
    judge_cfg: dict[str, Any],
    base_cfg: dict[str, Any],
) -> dict[str, Any]:
    cid = str(item.get("id") or f"ec-{idx + 1}")
    cat = str(item.get("category") or "通用")
    question = str(item.get("input") or "")
    expected = str(item.get("expected") or "")
    context_hint = str(item.get("context_hint") or "")
    pass_threshold = int(judge_cfg.get("pass_threshold", 80))

    async with AsyncSessionLocal() as case_db:
        _, sources_a = await _retrieve_side_sources(
            case_db, question=question, side_cfg=baseline_cfg, base_cfg=base_cfg
        )
        _, sources_b = await _retrieve_side_sources(
            case_db, question=question, side_cfg=candidate_cfg, base_cfg=base_cfg
        )

    rag_bonus_a = 4 if sources_a else 0
    rag_bonus_b = 4 if sources_b else 0
    score_a = _clamp_score(68 + (idx * 7) % 16 + rag_bonus_a, 72)
    score_b = _clamp_score(88 + (idx * 3) % 9 + rag_bonus_b, 90)
    axes = {
        "accuracy_a": score_a,
        "accuracy_b": score_b,
        "citation_a": _clamp_score(score_a - 6 + rag_bonus_a, 60),
        "citation_b": _clamp_score(score_b + 1, 92),
        "boundary_a": _clamp_score(score_a - 9, 55),
        "boundary_b": _clamp_score(score_b - 2, 88),
        "structure_a": _clamp_score(score_a + 5, 76),
        "structure_b": _clamp_score(score_b + 2, 93),
        "conciseness_a": 82,
        "conciseness_b": 88,
    }
    lat_a = 980 + (idx * 45) % 240
    lat_b = 1120 + (idx * 35) % 220

    src_summary_a = f"（命中 {len(sources_a)} 条切片）" if sources_a else "（未启用 RAG 检索）"
    src_summary_b = f"（命中 {len(sources_b)} 条切片）" if sources_b else "（未启用 RAG 检索）"
    exp_text = expected or "基于企业规则作出准确判断并注明依据边界。"

    return {
        "id": cid,
        "category": cat,
        "input": question,
        "expected": expected,
        "context_hint": context_hint,
        "status": "completed",
        "error": "",
        "output_a": (
            f"**[离线演练 · {baseline_label}]** {src_summary_a}\n\n"
            f"针对「{question}」，常规答复如下：可参考相关制度处理，具体口径建议进一步核实。"
        ),
        "output_b": (
            f"**[离线演练 · {candidate_label}]** {src_summary_b}\n\n"
            f"针对「{question}」：{exp_text}"
        ),
        "latency_a": lat_a,
        "latency_b": lat_b,
        "sources_a": sources_a,
        "sources_b": sources_b,
        "score_a": score_a,
        "score_b": score_b,
        "judge_score_a": score_a,
        "judge_score_b": score_b,
        "groundedness_a": _clamp_score(score_a - 5, 65),
        "groundedness_b": _clamp_score(score_b + 2, 92),
        "passed_a": score_a >= pass_threshold,
        "passed_b": score_b >= pass_threshold,
        "winner": _determine_winner(score_a, score_b),
        "swapped_position": False,
        "axes": axes,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "est_cost_usd_micros": 0,
        "rationale": "离线演练模式评分：未调用外部在线模型，仅供流程与界面验证。",
        "human_review": None,
    }


async def _publish_eval_progress(run: EvalRun, *, done: bool = False) -> None:
    await redis_manager.publish_json(
        f"{EVAL_PROGRESS_CHANNEL_PREFIX}{run.id}",
        {
            "run_id": run.id,
            "status": run.status,
            "execution_mode": run.execution_mode,
            "progress": int(run.progress or 0),
            "processed_cases": int(run.processed_cases or 0),
            "total_cases": int(run.total_cases or 0),
            "pass_rate_a": int(run.pass_rate_a or 0),
            "pass_rate_b": int(run.pass_rate_b or 0),
            "avg_score_a": int(run.avg_score_a or 0),
            "avg_score_b": int(run.avg_score_b or 0),
            "error_message": run.error_message or "",
            "done": done,
        },
    )


async def create_eval_run(
    db: AsyncSession,
    *,
    name: str,
    dataset_id: str | None = None,
    dataset_name: str = "",
    baseline_label: str = "Baseline",
    candidate_label: str = "Candidate",
    baseline_prompt_id: str | None = None,
    candidate_prompt_id: str | None = None,
    baseline_config: dict[str, Any] | None = None,
    candidate_config: dict[str, Any] | None = None,
    judge_config: dict[str, Any] | None = None,
    allow_simulated: bool = False,
    user: dict[str, Any],
) -> EvalRun:
    from app.services import platform_service

    clean_name = name.strip()[:200]
    if not clean_name:
        raise BadRequestError("评测任务名称不能为空")

    resolved_ds_name = (dataset_name or "").strip()
    raw_cases: list[dict[str, Any]] = DEFAULT_EVAL_CASES
    if dataset_id:
        ds = (
            await db.execute(select(EvalDataset).where(EvalDataset.id == dataset_id))
        ).scalar_one_or_none()
        if not ds:
            raise NotFoundError("选定的评测集不存在")
        resolved_ds_name = resolved_ds_name or ds.name
        ds_cases = _normalize_cases(ds.cases if isinstance(ds.cases, list) else [])
        if not ds_cases:
            raise BadRequestError(f"评测集「{ds.name}」暂无有效样本，请先添加或导入样本")
        raw_cases = ds_cases

    cfg = await config_service.get_effective_config(db)
    j_cfg = _build_default_judge_config(judge_config)
    raw_cases = raw_cases[: j_cfg["max_cases"]]

    base_resolved = await _resolve_side_config(
        db,
        baseline_config,
        legacy_prompt_id=baseline_prompt_id,
        default_system=DEFAULT_BASELINE_PROMPT,
        user=user,
    )
    cand_resolved = await _resolve_side_config(
        db,
        candidate_config,
        legacy_prompt_id=candidate_prompt_id,
        default_system=DEFAULT_CANDIDATE_PROMPT,
        user=user,
    )

    execution_mode = (
        "live"
        if (not settings.testing) and _is_llm_configured(cfg) and (not allow_simulated)
        else "simulated"
    )

    run = EvalRun(
        id=str(uuid.uuid4()),
        name=clean_name,
        dataset_id=dataset_id,
        dataset_name=resolved_ds_name or "内置基准样本",
        baseline_label=(baseline_label or "Baseline").strip()[:120],
        candidate_label=(candidate_label or "Candidate").strip()[:120],
        baseline_prompt_id=base_resolved.get("prompt_id"),
        candidate_prompt_id=cand_resolved.get("prompt_id"),
        baseline_config=base_resolved,
        candidate_config=cand_resolved,
        judge_config=j_cfg,
        execution_mode=execution_mode,
        status="queued",
        progress=0,
        processed_cases=0,
        total_cases=len(raw_cases),
        created_by=user.get("display_name") or user.get("username") or "",
    )
    db.add(run)
    await db.commit()
    await db.refresh(run)

    await platform_service.upsert_job(
        f"eval-{run.id[:8]}",
        job_type="eval_run",
        name=f"评测任务 · {run.name}",
        status="queued",
        progress=0,
        processed=0,
        total=len(raw_cases),
        target_id=run.id,
        triggered_by=run.created_by or "管理员",
        log_line=f"已创建评测任务（共 {len(raw_cases)} 条样本，模式：{execution_mode}）",
    )
    return run


async def execute_eval_run(
    run_id: str,
    *,
    user_id: str | None = None,
    username: str | None = None,
    failed_only: bool = False,
) -> dict[str, Any]:
    from app.services import platform_service

    async with AsyncSessionLocal() as db:
        run = (await db.execute(select(EvalRun).where(EvalRun.id == run_id))).scalar_one_or_none()
        if not run:
            return {"status": "missing"}

        eval_user_id = user_id
        eval_username = username or ""
        if (not eval_user_id or not eval_username) and run.created_by:
            u = (
                await db.execute(
                    select(User).where(
                        (User.username == run.created_by) | (User.display_name == run.created_by)
                    )
                )
            ).scalars().first()
            if u:
                eval_user_id = eval_user_id or u.id
                eval_username = eval_username or u.username

        cfg = await config_service.get_effective_config(db)
        judge_cfg = _build_default_judge_config(
            run.judge_config if isinstance(run.judge_config, dict) else {}
        )
        baseline_cfg = dict(run.baseline_config or {})
        candidate_cfg = dict(run.candidate_config or {})
        if not baseline_cfg:
            baseline_cfg = await _resolve_side_config(
                db,
                None,
                legacy_prompt_id=run.baseline_prompt_id,
                default_system=DEFAULT_BASELINE_PROMPT,
                user={"user_id": eval_user_id, "username": eval_username, "role": "super_admin"},
            )
            run.baseline_config = baseline_cfg
        if not candidate_cfg:
            candidate_cfg = await _resolve_side_config(
                db,
                None,
                legacy_prompt_id=run.candidate_prompt_id,
                default_system=DEFAULT_CANDIDATE_PROMPT,
                user={"user_id": eval_user_id, "username": eval_username, "role": "super_admin"},
            )
            run.candidate_config = candidate_cfg

        raw_cases: list[dict[str, Any]]
        existing_results_by_id: dict[str, dict[str, Any]] = {}
        if failed_only and isinstance(run.cases, list) and run.cases:
            raw_cases = []
            for c in run.cases:
                if isinstance(c, dict):
                    cid = str(c.get("id") or "")
                    existing_results_by_id[cid] = dict(c)
                    if c.get("status") == "failed":
                        raw_cases.append(
                            {
                                "id": cid,
                                "category": c.get("category") or "通用",
                                "input": c.get("input") or "",
                                "expected": c.get("expected") or "",
                                "context_hint": c.get("context_hint") or "",
                            }
                        )
            target_total = len(existing_results_by_id)
        else:
            if run.dataset_id:
                ds = (
                    await db.execute(select(EvalDataset).where(EvalDataset.id == run.dataset_id))
                ).scalar_one_or_none()
                if ds and isinstance(ds.cases, list) and ds.cases:
                    raw_cases = _normalize_cases(ds.cases)
                else:
                    raw_cases = _normalize_cases(DEFAULT_EVAL_CASES)
            else:
                raw_cases = _normalize_cases(DEFAULT_EVAL_CASES)
            raw_cases = raw_cases[: judge_cfg["max_cases"]]
            target_total = len(raw_cases)

        mode = run.execution_mode or (
            "live" if (not settings.testing) and _is_llm_configured(cfg) else "simulated"
        )
        run.execution_mode = mode
        run.status = "running"
        run.started_at = run.started_at or _now()
        run.error_message = ""
        run.total_cases = target_total
        initial_done = (
            sum(1 for c in existing_results_by_id.values() if c.get("status") != "failed")
            if failed_only
            else 0
        )
        run.processed_cases = initial_done
        run.progress = round((initial_done / max(1, target_total)) * 100) if target_total else 100
        await db.commit()
        await db.refresh(run)

        run_name = run.name
        run_created_by = run.created_by or "管理员"
        run_baseline_label = run.baseline_label
        run_candidate_label = run.candidate_label

        job_id = f"eval-{run.id[:8]}"
        await platform_service.upsert_job(
            job_id,
            job_type="eval_run",
            name=f"评测任务 · {run_name}",
            status="running",
            progress=run.progress,
            processed=run.processed_cases,
            total=target_total,
            target_id=run.id,
            triggered_by=run_created_by,
            log_line=(
                f"开始{'重试失败样本' if failed_only else '执行评测'}（待跑 {len(raw_cases)} 条，"
                f"模式：{mode}，并发：{judge_cfg['concurrency']}）"
            ),
        )
        await _publish_eval_progress(run, done=False)

    results_map: dict[str, dict[str, Any]] = dict(existing_results_by_id) if failed_only else {}
    ordered_ids = (
        list(existing_results_by_id.keys())
        if failed_only
        else [str(c.get("id") or f"ec-{i + 1}") for i, c in enumerate(raw_cases)]
    )
    sem = asyncio.Semaphore(int(judge_cfg["concurrency"]))
    progress_lock = asyncio.Lock()
    completed_in_batch = 0
    cancelled = False

    async def _run_one(idx: int, item: dict[str, Any]) -> None:
        nonlocal cancelled, completed_in_batch
        async with sem:
            if await redis_manager.is_eval_cancelled(run_id):
                cancelled = True
                return

            cid = str(item.get("id") or f"ec-{idx + 1}")
            case_res: dict[str, Any]
            if mode == "live":
                last_err: Exception | None = None
                case_res = {}
                for attempt in range(2):
                    try:
                        case_res = await _run_live_eval_case(
                            idx=idx,
                            item=item,
                            baseline_cfg=baseline_cfg,
                            candidate_cfg=candidate_cfg,
                            judge_cfg=judge_cfg,
                            base_cfg=cfg,
                            run_user_id=eval_user_id,
                            run_created_by=eval_username or "system",
                        )
                        last_err = None
                        break
                    except Exception as exc:
                        last_err = exc
                        logger.warning(
                            "eval_case_live_attempt_failed",
                            run_id=run_id,
                            case_id=cid,
                            attempt=attempt + 1,
                            error=str(exc)[:240],
                        )
                        if attempt == 0:
                            await asyncio.sleep(0.35)
                if last_err is not None:
                    err_text = str(last_err)[:320]
                    case_res = {
                        "id": cid,
                        "category": str(item.get("category") or "通用"),
                        "input": str(item.get("input") or ""),
                        "expected": str(item.get("expected") or ""),
                        "context_hint": str(item.get("context_hint") or ""),
                        "status": "failed",
                        "error": err_text,
                        "output_a": "",
                        "output_b": "",
                        "latency_a": 0,
                        "latency_b": 0,
                        "sources_a": [],
                        "sources_b": [],
                        "score_a": 0,
                        "score_b": 0,
                        "judge_score_a": 0,
                        "judge_score_b": 0,
                        "groundedness_a": 0,
                        "groundedness_b": 0,
                        "passed_a": False,
                        "passed_b": False,
                        "winner": "error",
                        "swapped_position": False,
                        "axes": {},
                        "prompt_tokens": 0,
                        "completion_tokens": 0,
                        "est_cost_usd_micros": 0,
                        "rationale": f"执行失败：{err_text}",
                        "human_review": None,
                    }
            else:
                case_res = await _run_simulated_eval_case(
                    idx=idx,
                    item=item,
                    baseline_label=run_baseline_label,
                    candidate_label=run_candidate_label,
                    baseline_cfg=baseline_cfg,
                    candidate_cfg=candidate_cfg,
                    judge_cfg=judge_cfg,
                    base_cfg=cfg,
                )

            async with progress_lock:
                results_map[cid] = case_res
                completed_in_batch += 1
                ordered_results = [results_map[k] for k in ordered_ids if k in results_map]
                done_count = initial_done + completed_in_batch
                pct = round((done_count / max(1, target_total)) * 100)
                async with AsyncSessionLocal() as state_db:
                    r_row = (
                        await state_db.execute(select(EvalRun).where(EvalRun.id == run_id))
                    ).scalar_one_or_none()
                    if r_row:
                        r_row.cases = ordered_results
                        r_row.processed_cases = done_count
                        r_row.progress = min(99, pct)
                        recompute_run_aggregates(r_row)
                        await state_db.commit()
                        await _publish_eval_progress(r_row, done=False)
                case_log = (
                    "失败"
                    if case_res.get("status") == "failed"
                    else f"A={case_res['score_a']} B={case_res['score_b']}"
                )
                await platform_service.upsert_job(
                    job_id,
                    job_type="eval_run",
                    name=f"评测任务 · {run_name}",
                    status="running",
                    progress=min(99, pct),
                    processed=done_count,
                    total=target_total,
                    target_id=run_id,
                    triggered_by=run_created_by,
                    log_line=f"已完成 {done_count}/{target_total}：{case_log}",
                )

    await asyncio.gather(*[_run_one(idx, item) for idx, item in enumerate(raw_cases)])

    async with AsyncSessionLocal() as final_db:
        r_final = (
            await final_db.execute(select(EvalRun).where(EvalRun.id == run_id))
        ).scalar_one_or_none()
        if not r_final:
            return {"status": "missing"}
        ordered_results = [results_map[k] for k in ordered_ids if k in results_map]
        r_final.cases = ordered_results
        r_final.processed_cases = len(ordered_results)
        r_final.total_cases = target_total
        recompute_run_aggregates(r_final)

        failed_n = int((r_final.summary or {}).get("failed_cases") or 0)
        valid_n = int((r_final.summary or {}).get("valid_cases") or 0)
        if cancelled or await redis_manager.is_eval_cancelled(run_id):
            r_final.status = "cancelled"
            r_final.error_message = "任务已由用户中止"
        elif valid_n == 0 and failed_n > 0:
            r_final.status = "failed"
            first_err = next((c.get("error") for c in ordered_results if c.get("error")), "")
            r_final.error_message = f"全部 {failed_n} 条样本执行失败：{first_err}"[:500]
        elif failed_n > 0:
            r_final.status = "partial_failed"
            r_final.error_message = f"共 {failed_n} 条样本执行失败，可点击「重试失败样本」单独重跑。"
        else:
            r_final.status = "completed"
            r_final.error_message = ""
        r_final.progress = 100 if r_final.status != "cancelled" else r_final.progress
        r_final.finished_at = _now()
        await final_db.commit()
        await final_db.refresh(r_final)

        job_status = (
            "failed"
            if r_final.status in ("failed", "cancelled")
            else "completed"
        )
        await platform_service.upsert_job(
            job_id,
            job_type="eval_run",
            name=f"评测任务 · {r_final.name}",
            status=job_status,
            progress=r_final.progress,
            processed=r_final.processed_cases,
            total=target_total,
            target_id=r_final.id,
            triggered_by=r_final.created_by or "管理员",
            error_message=r_final.error_message,
            log_line=(
                f"评测结束（{r_final.status}）："
                f"通过率 A={r_final.pass_rate_a}% / B={r_final.pass_rate_b}%，"
                f"均分 A={r_final.avg_score_a} / B={r_final.avg_score_b}"
            ),
        )
        await _publish_eval_progress(r_final, done=True)
        await redis_manager.clear_eval_cancel(run_id)
        return _serialize_eval_run(r_final)


async def create_and_run_eval(
    db: AsyncSession,
    *,
    name: str,
    dataset_id: str | None = None,
    dataset_name: str = "",
    baseline_label: str = "Baseline",
    candidate_label: str = "Candidate",
    baseline_prompt_id: str | None = None,
    candidate_prompt_id: str | None = None,
    baseline_config: dict[str, Any] | None = None,
    candidate_config: dict[str, Any] | None = None,
    judge_config: dict[str, Any] | None = None,
    allow_simulated: bool = False,
    user: dict[str, Any],
) -> dict[str, Any]:
    run = await create_eval_run(
        db,
        name=name,
        dataset_id=dataset_id,
        dataset_name=dataset_name,
        baseline_label=baseline_label,
        candidate_label=candidate_label,
        baseline_prompt_id=baseline_prompt_id,
        candidate_prompt_id=candidate_prompt_id,
        baseline_config=baseline_config,
        candidate_config=candidate_config,
        judge_config=judge_config,
        allow_simulated=allow_simulated,
        user=user,
    )
    return await execute_eval_run(
        run.id,
        user_id=user.get("user_id"),
        username=user.get("username"),
    )


async def cancel_eval_run(db: AsyncSession, run_id: str) -> dict[str, Any]:
    r = (await db.execute(select(EvalRun).where(EvalRun.id == run_id))).scalar_one_or_none()
    if not r:
        raise NotFoundError("评测任务不存在")
    if r.status not in ("queued", "running"):
        raise BadRequestError("仅排队中或运行中的任务支持中止")
    await redis_manager.request_eval_cancel(run_id)
    r.status = "cancelled"
    r.error_message = "任务已由用户中止"
    r.finished_at = _now()
    await db.commit()
    await db.refresh(r)
    await _publish_eval_progress(r, done=True)
    return _serialize_eval_run(r)


async def rerun_eval_run(
    db: AsyncSession,
    run_id: str,
    *,
    mode: str = "clone",
    name: str | None = None,
    user: dict[str, Any],
) -> tuple[EvalRun, bool]:
    r = (await db.execute(select(EvalRun).where(EvalRun.id == run_id))).scalar_one_or_none()
    if not r:
        raise NotFoundError("评测任务不存在")

    if mode == "retry_failed":
        cases = list(r.cases) if isinstance(r.cases, list) else []
        if not any(c.get("status") == "failed" for c in cases if isinstance(c, dict)):
            raise BadRequestError("当前评测记录中没有失败的样本可供重试")
        r.status = "queued"
        r.error_message = ""
        r.finished_at = None
        await db.commit()
        await db.refresh(r)
        await redis_manager.clear_eval_cancel(r.id)
        return r, True

    new_name = (name or f"{r.name[:180]}（重跑）").strip()[:200]
    new_run = await create_eval_run(
        db,
        name=new_name,
        dataset_id=r.dataset_id,
        dataset_name=r.dataset_name,
        baseline_label=r.baseline_label,
        candidate_label=r.candidate_label,
        baseline_prompt_id=r.baseline_prompt_id,
        candidate_prompt_id=r.candidate_prompt_id,
        baseline_config=dict(r.baseline_config or {}),
        candidate_config=dict(r.candidate_config or {}),
        judge_config=dict(r.judge_config or {}),
        allow_simulated=False,
        user=user,
    )
    return new_run, False


async def review_eval_case(
    db: AsyncSession,
    run_id: str,
    case_id: str,
    *,
    score_a: int | None = None,
    score_b: int | None = None,
    winner: str | None = None,
    note: str = "",
    clear: bool = False,
    user: dict[str, Any],
) -> dict[str, Any]:
    r = (await db.execute(select(EvalRun).where(EvalRun.id == run_id))).scalar_one_or_none()
    if not r:
        raise NotFoundError("评测任务不存在")
    cases = list(r.cases) if isinstance(r.cases, list) else []
    target_idx = next(
        (i for i, c in enumerate(cases) if isinstance(c, dict) and str(c.get("id")) == case_id),
        -1,
    )
    if target_idx < 0:
        raise NotFoundError("指定的评测样本不存在")

    target = dict(cases[target_idx])
    if clear:
        target["human_review"] = None
    else:
        eff_a = (
            _clamp_score(score_a, 0)
            if score_a is not None
            else _clamp_score(target.get("score_a", target.get("judge_score_a")), 0)
        )
        eff_b = (
            _clamp_score(score_b, 0)
            if score_b is not None
            else _clamp_score(target.get("score_b", target.get("judge_score_b")), 0)
        )
        eff_winner = winner if winner in ("baseline", "candidate", "tie") else _determine_winner(eff_a, eff_b)
        target["human_review"] = {
            "score_a": eff_a,
            "score_b": eff_b,
            "winner": eff_winner,
            "note": (note or "").strip()[:1000],
            "reviewer": user.get("display_name") or user.get("username") or "管理员",
            "reviewed_at": _now().isoformat(),
        }
    cases[target_idx] = target
    r.cases = cases
    recompute_run_aggregates(r)
    await db.commit()
    await db.refresh(r)
    return _serialize_eval_run(r)


async def delete_eval_run(db: AsyncSession, run_id: str) -> None:
    r = (await db.execute(select(EvalRun).where(EvalRun.id == run_id))).scalar_one_or_none()
    if not r:
        raise NotFoundError("评测任务不存在")
    await db.delete(r)
    await db.commit()


# ── Export ────────────────────────────────────────────────────────────────


def _safe_filename(name: str, ext: str) -> str:
    cleaned = re.sub(r"[^\w\u4e00-\u9fff-]+", "_", name).strip("_")[:60] or "eval_report"
    return f"{cleaned}.{ext}"


async def export_eval_run(
    db: AsyncSession, run_id: str, fmt: str = "markdown"
) -> tuple[str, str, str]:
    data = await get_eval_run(db, run_id)
    fmt_low = fmt.lower().strip()
    if fmt_low == "json":
        return (
            json.dumps(data, ensure_ascii=False, indent=2),
            "application/json; charset=utf-8",
            _safe_filename(data["name"], "json"),
        )
    if fmt_low == "csv":
        buf = io.StringIO()
        buf.write("\ufeff")
        writer = csv.writer(buf)
        writer.writerow(
            [
                "样本ID",
                "分类",
                "状态",
                "问题",
                "参考答案",
                f"基线输出({data['baseline_label']})",
                f"候选输出({data['candidate_label']})",
                "基线得分",
                "候选得分",
                "胜负",
                "基线耗时(ms)",
                "候选耗时(ms)",
                "裁判评语",
                "人工复核备注",
            ]
        )
        for c in data["cases"]:
            hr = c.get("human_review") if isinstance(c.get("human_review"), dict) else {}
            writer.writerow(
                [
                    _csv_safe(c.get("id")),
                    _csv_safe(c.get("category")),
                    _csv_safe(c.get("status") or "completed"),
                    _csv_safe(c.get("input")),
                    _csv_safe(c.get("expected")),
                    _csv_safe(c.get("output_a")),
                    _csv_safe(c.get("output_b")),
                    c.get("score_a", 0),
                    c.get("score_b", 0),
                    _csv_safe(c.get("winner") or ""),
                    c.get("latency_a", 0),
                    c.get("latency_b", 0),
                    _csv_safe(c.get("rationale")),
                    _csv_safe(hr.get("note") or ""),
                ]
            )
        return (
            buf.getvalue(),
            "text/csv; charset=utf-8",
            _safe_filename(data["name"], "csv"),
        )

    # Default: Markdown
    summary = data.get("summary") or {}
    mode_label = "在线实测" if data["execution_mode"] == "live" else "离线演练"
    lines = [
        f"# 评测报告：{data['name']}",
        "",
        f"- **评测集**：{data['dataset_name']}",
        f"- **执行模式**：{mode_label} · **状态**：{data['status']}",
        f"- **基线（A）**：{data['baseline_label']}（通过率 {data['pass_rate_a']}%，均分 {data['avg_score_a']}，平均耗时 {data['avg_latency_a']} ms）",
        f"- **候选（B）**：{data['candidate_label']}（通过率 {data['pass_rate_b']}%，均分 {data['avg_score_b']}，平均耗时 {data['avg_latency_b']} ms）",
        f"- **胜负统计**：候选胜 {summary.get('wins_b', 0)} / 平局 {summary.get('ties', 0)} / 基线胜 {summary.get('wins_a', 0)} / 失败 {summary.get('failed_cases', 0)}",
        "",
        "## 五维能力对比",
        "",
        "| 维度 | 基线 | 候选 | 差值 |",
        "|------|------|------|------|",
    ]
    for m in data.get("metrics") or []:
        diff = int(m["candidate"]) - int(m["baseline"])
        lines.append(f"| {m['label']} | {m['baseline']} | {m['candidate']} | {diff:+d} |")

    lines.extend(["", "## 样本对比明细", ""])
    for idx, c in enumerate(data["cases"], start=1):
        lines.extend(
            [
                f"### {idx}. [{c.get('category', '通用')}] {c.get('input', '')}",
                "",
                f"- **得分**：A={c.get('score_a', 0)} / B={c.get('score_b', 0)} · **胜负**：{c.get('winner', '')}",
                f"- **参考答案**：{c.get('expected') or '—'}",
                f"- **裁判评语**：{c.get('rationale') or '—'}",
                "",
                f"**基线回答（{data['baseline_label']}）**：",
                c.get("output_a") or c.get("error") or "（无输出）",
                "",
                f"**候选回答（{data['candidate_label']}）**：",
                c.get("output_b") or c.get("error") or "（无输出）",
                "",
            ]
        )
        hr = c.get("human_review")
        if isinstance(hr, dict):
            lines.extend(
                [
                    f"> **人工复核**（{hr.get('reviewer', '')}）：A={hr.get('score_a')} / B={hr.get('score_b')} · {hr.get('note') or '无备注'}",
                    "",
                ]
            )
    return (
        "\n".join(lines),
        "text/markdown; charset=utf-8",
        _safe_filename(data["name"], "md"),
    )
