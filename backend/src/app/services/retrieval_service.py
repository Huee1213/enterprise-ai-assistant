"""Hybrid retrieval service: PostgreSQL 17 pgvector HNSW + jieba tsvector RRF + pluggable Reranker."""

from __future__ import annotations

import asyncio
import math
import re
from typing import Any

import httpx
import structlog
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import is_postgres_session
from app.documents.chunker import tokenize_for_search
from app.models.knowledge import Document, DocumentChunk, KBMember, KnowledgeBase
from app.models.user import User
from app.services import config_service, embedding_service

logger = structlog.get_logger(__name__)

_local_reranker_cache: dict[str, Any] = {}
_SAFE_TS_TOKEN_RE = re.compile(r"[\w\u4e00-\u9fff]+")
_LEX_STOPWORDS = frozenset(
    {
        "的", "了", "是", "吗", "呢", "啊", "吧", "呀", "么", "在", "有", "和", "与", "或",
        "为", "我", "你", "他", "她", "它", "这", "那", "也", "都", "就", "把", "被", "给",
        "什么", "多少", "请问", "怎么", "如何", "哪些", "哪个", "哪里", "有没有", "是否", "能否",
        "可以", "告诉", "一下", "一下吗", "一个", "我们", "你们", "他们",
        "a", "an", "the", "is", "are", "was", "were", "be", "to", "of", "in", "on", "for",
        "with", "and", "or", "at", "by", "what", "how", "which", "who", "where", "when",
        "do", "does", "did", "can", "could", "would", "please",
    }
)


def _build_or_tsquery(query_tokens: str, *, max_terms: int = 24) -> str:
    """Build a safe OR-joined PostgreSQL `simple` tsquery from space-delimited jieba tokens."""
    raw_terms = _SAFE_TS_TOKEN_RE.findall((query_tokens or "").lower())
    seen: set[str] = set()
    filtered: list[str] = []
    fallback: list[str] = []
    for tok in raw_terms:
        if not tok or tok in seen:
            continue
        seen.add(tok)
        fallback.append(tok)
        if tok not in _LEX_STOPWORDS:
            filtered.append(tok)
    chosen = (filtered or fallback)[:max_terms]
    return " | ".join(chosen)


async def get_allowed_kb_ids(
    db: AsyncSession,
    user: dict[str, Any],
    requested_kb_ids: list[str] | None = None,
    *,
    admin_bypass: bool = False,
    include_archived: bool = False,
) -> list[str]:
    """Compute ACL-filtered KnowledgeBase IDs visible to `user`."""
    stmt = select(KnowledgeBase)
    if not include_archived:
        stmt = stmt.where(KnowledgeBase.is_archived.is_(False))
    all_kbs = (await db.execute(stmt)).scalars().all()
    if not all_kbs:
        return []

    is_super = bool(user.get("is_super_admin")) or user.get("role") == "super_admin"
    perms = set(user.get("permissions") or [])
    can_bypass = is_super or (admin_bypass and "knowledge.manage" in perms)

    if can_bypass:
        allowed = {kb.id for kb in all_kbs}
    else:
        user_id = str(user.get("user_id") or user.get("id") or "")
        member_kb_ids: set[str] = set()
        if user_id:
            member_kb_ids = set(
                (
                    await db.execute(select(KBMember.kb_id).where(KBMember.user_id == user_id))
                ).scalars().all()
            )
        has_dept_kb = any(kb.visibility == "department" for kb in all_kbs)
        raw_dept = user.get("department")
        if has_dept_kb and (raw_dept is None or not str(raw_dept).strip()) and user_id:
            db_dept = (
                await db.execute(select(User.department).where(User.id == user_id))
            ).scalar_one_or_none()
            user_dept = (db_dept or "默认部门").strip()
        else:
            user_dept = (str(raw_dept) if raw_dept is not None else "默认部门").strip() or "默认部门"

        allowed = set()
        for kb in all_kbs:
            if kb.visibility == "public":
                allowed.add(kb.id)
            elif kb.visibility == "department":
                depts = {
                    str(d).strip()
                    for d in (kb.allowed_departments if isinstance(kb.allowed_departments, list) else [])
                    if str(d).strip()
                }
                if (
                    user_dept in depts
                    or kb.id in member_kb_ids
                    or (user_id and kb.created_by == user_id)
                ):
                    allowed.add(kb.id)
            elif kb.id in member_kb_ids or (user_id and kb.created_by == user_id):
                allowed.add(kb.id)

    key_kb_allowlist = user.get("api_key_allowed_kb_ids")
    if isinstance(key_kb_allowlist, list) and len(key_kb_allowlist) > 0:
        allowed = allowed.intersection({str(kb_id) for kb_id in key_kb_allowlist if kb_id})

    if requested_kb_ids:
        return [kb_id for kb_id in requested_kb_ids if kb_id in allowed]
    return sorted(allowed)


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def _lexical_score(query_tokens: list[str], doc_tokens: str, doc_content: str) -> float:
    if not query_tokens:
        return 0.0
    hay_tokens = set((doc_tokens or "").lower().split())
    hay_raw = (doc_content or "").lower()
    hits = 0.0
    for qt in query_tokens:
        if qt in hay_tokens:
            hits += 1.0
        elif qt in hay_raw:
            hits += 0.5
    return hits / max(1, len(query_tokens))


def compute_rrf_score(
    vec_rank: int | None,
    lex_rank: int | None,
    *,
    w_vec: float = 1.0,
    w_lex: float = 1.0,
    k: int = 60,
) -> float:
    score = 0.0
    if vec_rank is not None:
        score += w_vec / (k + vec_rank)
    if lex_rank is not None:
        score += w_lex / (k + lex_rank)
    return score


async def _retrieve_postgres(
    db: AsyncSession,
    *,
    query_vec: list[float] | None,
    query_dim: int,
    query_tokens: str,
    allowed_kb_ids: list[str],
    doc_ids: list[str] | None,
    mode: str,
    w_vec: float,
    w_lex: float,
    candidate_k: int,
    limit: int,
    rrf_k: int = 60,
) -> list[dict[str, Any]]:
    ts_query = _build_or_tsquery(query_tokens)
    use_vec = mode in ("hybrid", "vector") and bool(query_vec) and 1 <= query_dim <= 4000
    use_lex = mode in ("hybrid", "keyword") and bool(ts_query)

    if not use_vec and not use_lex:
        return []

    # pgvector 0.8+ iterative scan inside a savepoint so older builds never abort the tx
    if use_vec:
        try:
            async with db.begin_nested():
                await db.execute(text("SET LOCAL hnsw.iterative_scan = relaxed_order"))
        except Exception:
            pass

    params: dict[str, Any] = {
        "kb_ids": allowed_kb_ids,
        "candidate_k": candidate_k,
        "limit": limit,
        "w_vec": w_vec if use_vec else 0.0,
        "w_lex": w_lex if use_lex else 0.0,
        "rrf_k": float(max(1, min(200, int(rrf_k or 60)))),
    }
    doc_filter_sql = ""
    if doc_ids:
        params["doc_ids"] = doc_ids
        doc_filter_sql = " AND d.id = ANY(:doc_ids)"

    ctes: list[str] = []
    if use_vec:
        dim_lit = int(query_dim)  # strictly validated 1..4000 above
        params["qvec"] = "[" + ",".join(f"{x:.7f}" for x in (query_vec or [])) + "]"
        params["qdim"] = dim_lit
        ctes.append(
            f"""semantic AS (
                SELECT dc.id,
                       ROW_NUMBER() OVER (ORDER BY (dc.embedding::vector({dim_lit})) <=> CAST(:qvec AS vector({dim_lit}))) AS rank,
                       1.0 - ((dc.embedding::vector({dim_lit})) <=> CAST(:qvec AS vector({dim_lit}))) AS vec_score
                FROM document_chunks dc
                JOIN documents d ON d.id = dc.doc_id
                WHERE dc.kb_id = ANY(:kb_ids)
                  AND dc.embedding_dim = :qdim
                  AND dc.embedding IS NOT NULL
                  AND dc.is_enabled = TRUE
                  AND d.status = 'ready'
                  AND d.is_enabled = TRUE{doc_filter_sql}
                ORDER BY (dc.embedding::vector({dim_lit})) <=> CAST(:qvec AS vector({dim_lit}))
                LIMIT :candidate_k
            )"""
        )
    else:
        ctes.append(
            "semantic AS (SELECT NULL::varchar AS id, NULL::bigint AS rank, 0.0::float AS vec_score WHERE FALSE)"
        )

    if use_lex:
        params["qtsquery"] = ts_query
        ctes.append(
            f"""lexical AS (
                SELECT dc.id,
                       ROW_NUMBER() OVER (ORDER BY ts_rank_cd(dc.search_vector, to_tsquery('simple', :qtsquery)) DESC) AS rank,
                       ts_rank_cd(dc.search_vector, to_tsquery('simple', :qtsquery)) AS lex_score
                FROM document_chunks dc
                JOIN documents d ON d.id = dc.doc_id
                WHERE dc.kb_id = ANY(:kb_ids)
                  AND dc.search_vector @@ to_tsquery('simple', :qtsquery)
                  AND dc.is_enabled = TRUE
                  AND d.status = 'ready'
                  AND d.is_enabled = TRUE{doc_filter_sql}
                ORDER BY lex_score DESC
                LIMIT :candidate_k
            )"""
        )
    else:
        ctes.append(
            "lexical AS (SELECT NULL::varchar AS id, NULL::bigint AS rank, 0.0::float AS lex_score WHERE FALSE)"
        )

    sql = f"""
        WITH {", ".join(ctes)}
        SELECT c.id AS chunk_id, c.doc_id, c.kb_id, c.chunk_index, c.content,
               c.token_count, c.metadata AS chunk_metadata,
               d.filename AS source, k.name AS kb_name,
               COALESCE(s.vec_score, 0.0) AS vec_score,
               COALESCE(l.lex_score, 0.0) AS lex_score,
               (COALESCE(:w_vec / (:rrf_k + s.rank), 0.0) + COALESCE(:w_lex / (:rrf_k + l.rank), 0.0)) AS rrf_score,
               CASE
                   WHEN s.id IS NOT NULL AND l.id IS NOT NULL THEN 'hybrid'
                   WHEN s.id IS NOT NULL THEN 'vector'
                   ELSE 'keyword'
               END AS match_type
        FROM document_chunks c
        JOIN documents d ON d.id = c.doc_id
        JOIN knowledge_bases k ON k.id = c.kb_id
        LEFT JOIN semantic s ON c.id = s.id
        LEFT JOIN lexical l ON c.id = l.id
        WHERE (s.id IS NOT NULL OR l.id IS NOT NULL)
        ORDER BY rrf_score DESC
        LIMIT :limit
    """
    rows = (await db.execute(text(sql), params)).mappings().all()
    return [
        {
            "chunk_id": str(r["chunk_id"]),
            "kb_id": str(r["kb_id"]),
            "kb_name": str(r["kb_name"]),
            "doc_id": str(r["doc_id"]),
            "source": str(r["source"]),
            "chunk_index": int(r["chunk_index"]),
            "token_count": int(r["token_count"] or 0),
            "metadata": dict(r["chunk_metadata"]) if isinstance(r["chunk_metadata"], dict) else {},
            "content": str(r["content"]),
            "vec_score": round(float(r["vec_score"]), 4),
            "lex_score": round(float(r["lex_score"]), 4),
            "vector_score": round(float(r["vec_score"]), 4),
            "bm25_score": round(float(r["lex_score"]), 4),
            "rrf_score": round(float(r["rrf_score"]), 6),
            "score": round(float(r["rrf_score"]), 6),
            "rerank_score": None,
            "match_type": str(r["match_type"]),
        }
        for r in rows
    ]


async def _retrieve_sqlite_fallback(
    db: AsyncSession,
    *,
    query_vec: list[float] | None,
    query_tokens: str,
    allowed_kb_ids: list[str],
    doc_ids: list[str] | None,
    mode: str,
    w_vec: float,
    w_lex: float,
    candidate_k: int,
    limit: int,
    rrf_k: int = 60,
) -> list[dict[str, Any]]:
    stmt = (
        select(DocumentChunk, Document.filename, KnowledgeBase.name)
        .join(Document, Document.id == DocumentChunk.doc_id)
        .join(KnowledgeBase, KnowledgeBase.id == DocumentChunk.kb_id)
        .where(
            DocumentChunk.kb_id.in_(allowed_kb_ids),
            Document.status == "ready",
            Document.is_enabled.is_(True),
            DocumentChunk.is_enabled.is_(True),
        )
    )
    if doc_ids:
        stmt = stmt.where(Document.id.in_(doc_ids))
    rows = (await db.execute(stmt)).all()

    q_tok_list = [t for t in query_tokens.lower().split() if t]
    use_vec = mode in ("hybrid", "vector") and bool(query_vec)
    use_lex = mode in ("hybrid", "keyword") and bool(q_tok_list)

    vec_scored: list[tuple[str, float]] = []
    lex_scored: list[tuple[str, float]] = []
    row_map: dict[str, tuple[DocumentChunk, str, str]] = {}

    for chunk, filename, kb_name in rows:
        row_map[chunk.id] = (chunk, filename, kb_name)
        if use_vec and isinstance(chunk.embedding, list) and chunk.embedding:
            sim = _cosine_similarity(query_vec or [], chunk.embedding)
            if sim > 0:
                vec_scored.append((chunk.id, sim))
        if use_lex:
            ls = _lexical_score(q_tok_list, chunk.search_tokens, chunk.content)
            if ls > 0:
                lex_scored.append((chunk.id, ls))

    vec_scored.sort(key=lambda x: x[1], reverse=True)
    lex_scored.sort(key=lambda x: x[1], reverse=True)

    vec_ranks = {cid: (idx + 1, score) for idx, (cid, score) in enumerate(vec_scored[:candidate_k])}
    lex_ranks = {cid: (idx + 1, score) for idx, (cid, score) in enumerate(lex_scored[:candidate_k])}

    candidate_ids = set(vec_ranks) | set(lex_ranks)
    eff_rrf_k = max(1, min(200, int(rrf_k or 60)))
    results: list[dict[str, Any]] = []
    for cid in candidate_ids:
        chunk, filename, kb_name = row_map[cid]
        v_rank, v_score = vec_ranks.get(cid, (None, 0.0))
        l_rank, l_score = lex_ranks.get(cid, (None, 0.0))
        rrf = compute_rrf_score(
            v_rank,
            l_rank,
            w_vec=w_vec if use_vec else 0.0,
            w_lex=w_lex if use_lex else 0.0,
            k=eff_rrf_k,
        )
        match_type = "hybrid" if (v_rank and l_rank) else ("vector" if v_rank else "keyword")
        results.append(
            {
                "chunk_id": chunk.id,
                "kb_id": chunk.kb_id,
                "kb_name": kb_name,
                "doc_id": chunk.doc_id,
                "source": filename,
                "chunk_index": chunk.chunk_index,
                "token_count": int(chunk.token_count or 0),
                "metadata": dict(chunk.chunk_metadata) if isinstance(chunk.chunk_metadata, dict) else {},
                "content": chunk.content,
                "vec_score": round(v_score, 4),
                "lex_score": round(l_score, 4),
                "vector_score": round(v_score, 4),
                "bm25_score": round(l_score, 4),
                "rrf_score": round(rrf, 6),
                "score": round(rrf, 6),
                "rerank_score": None,
                "match_type": match_type,
            }
        )
    results.sort(key=lambda x: x["rrf_score"], reverse=True)
    return results[:limit]


async def _rerank(
    query: str, candidates: list[dict[str, Any]], cfg: dict[str, Any]
) -> list[dict[str, Any]]:
    provider = str(cfg.get("rerank_provider") or "none").lower()
    model = str(cfg.get("rerank_model") or "").strip()
    if provider == "none" or not model or not candidates:
        return candidates

    docs = [c["content"] for c in candidates]
    if provider == "api":
        api_key = str(cfg.get("rerank_api_key") or "").strip()
        api_base = str(cfg.get("rerank_api_base") or "").strip().rstrip("/")
        if not api_key or not api_base:
            return candidates
        url = api_base if api_base.endswith("/rerank") else f"{api_base}/rerank"
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(
                    url,
                    headers={"Authorization": f"Bearer {api_key}"},
                    json={"model": model, "query": query, "documents": docs},
                )
                resp.raise_for_status()
                payload = resp.json()
                for item in payload.get("results", []):
                    idx = int(item.get("index", -1))
                    score = float(item.get("relevance_score", item.get("score", 0.0)))
                    if 0 <= idx < len(candidates):
                        candidates[idx]["rerank_score"] = round(score, 4)
                        candidates[idx]["score"] = round(score, 4)
                candidates.sort(
                    key=lambda x: x["rerank_score"] if x["rerank_score"] is not None else -1.0,
                    reverse=True,
                )
        except Exception as exc:
            logger.warning("rerank_api_failed", error=str(exc))
        return candidates

    if provider == "local":
        try:
            def _run_local() -> list[float]:
                if model not in _local_reranker_cache:
                    from fastembed.rerank.cross_encoder import TextCrossEncoder

                    _local_reranker_cache[model] = TextCrossEncoder(model_name=model)
                return list(_local_reranker_cache[model].rerank(query, docs))

            scores = await asyncio.to_thread(_run_local)
            for idx, s in enumerate(scores):
                if idx < len(candidates):
                    candidates[idx]["rerank_score"] = round(float(s), 4)
                    candidates[idx]["score"] = round(float(s), 4)
            candidates.sort(
                key=lambda x: x["rerank_score"] if x["rerank_score"] is not None else -1.0,
                reverse=True,
            )
        except Exception as exc:
            logger.warning("rerank_local_failed", error=str(exc))
        return candidates

    return candidates


async def retrieve(
    db: AsyncSession,
    *,
    query: str,
    allowed_kb_ids: list[str],
    mode: str | None = None,
    top_k: int | None = None,
    use_rerank: bool = True,
    score_threshold: float | None = None,
    rrf_vector_weight: float | None = None,
    rrf_keyword_weight: float | None = None,
    rrf_k: int | None = None,
    doc_ids: list[str] | None = None,
    cfg: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    if not allowed_kb_ids or not query.strip():
        return []

    cfg = cfg or await config_service.get_effective_config(db)
    eff_mode = (mode or str(cfg.get("retrieval_mode") or "hybrid")).lower()
    if eff_mode not in ("hybrid", "vector", "keyword"):
        eff_mode = "hybrid"

    final_k = int(top_k or cfg.get("top_k") or 5)
    rerank_top_n = max(final_k, int(cfg.get("rerank_top_n") or 20))
    candidate_k = max(rerank_top_n, 20)
    eff_rrf_k = max(1, min(200, int(rrf_k if rrf_k is not None else (cfg.get("rrf_k") or 60))))
    w_vec = float(
        rrf_vector_weight
        if rrf_vector_weight is not None
        else (cfg.get("rrf_vector_weight") if cfg.get("rrf_vector_weight") is not None else 1.0)
    )
    w_lex = float(
        rrf_keyword_weight
        if rrf_keyword_weight is not None
        else (cfg.get("rrf_keyword_weight") if cfg.get("rrf_keyword_weight") is not None else 1.0)
    )
    threshold = float(
        score_threshold if score_threshold is not None else (cfg.get("score_threshold") or 0.0)
    )

    q_vec: list[float] | None = None
    q_dim = 0
    if eff_mode in ("hybrid", "vector"):
        try:
            q_vec, q_dim, _ = await embedding_service.embed_query(query, cfg)
        except Exception as exc:
            logger.warning("query_embed_failed_fallback_to_keyword", error=str(exc))
            if eff_mode == "vector":
                return []
            eff_mode = "keyword"

    q_tokens = tokenize_for_search(query)

    if is_postgres_session(db):
        hits = await _retrieve_postgres(
            db,
            query_vec=q_vec,
            query_dim=q_dim,
            query_tokens=q_tokens,
            allowed_kb_ids=allowed_kb_ids,
            doc_ids=doc_ids,
            mode=eff_mode,
            w_vec=w_vec,
            w_lex=w_lex,
            candidate_k=candidate_k,
            limit=rerank_top_n,
            rrf_k=eff_rrf_k,
        )
    else:
        hits = await _retrieve_sqlite_fallback(
            db,
            query_vec=q_vec,
            query_tokens=q_tokens,
            allowed_kb_ids=allowed_kb_ids,
            doc_ids=doc_ids,
            mode=eff_mode,
            w_vec=w_vec,
            w_lex=w_lex,
            candidate_k=candidate_k,
            limit=rerank_top_n,
            rrf_k=eff_rrf_k,
        )

    if use_rerank:
        hits = await _rerank(query, hits, cfg)

    if threshold > 0:
        # Compare against vec_score or rerank_score since raw RRF scores are small (~0.016-0.033)
        filtered = []
        for h in hits:
            cmp_score = h["rerank_score"] if h["rerank_score"] is not None else (
                h["vec_score"] if h["vec_score"] > 0 else h["score"]
            )
            if cmp_score >= threshold or h["match_type"] == "keyword":
                filtered.append(h)
        hits = filtered

    return hits[:final_k]
