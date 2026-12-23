"""Embedding engine (local FastEmbed + OpenAI-compatible remote) and byte-level model downloader."""

from __future__ import annotations

import os

os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
os.environ["HF_HUB_DISABLE_XET"] = "1"

import asyncio
import shutil
import threading
from collections.abc import Callable
from functools import lru_cache
from typing import Any

import structlog

from app.core.config import settings

logger = structlog.get_logger(__name__)

FALLBACK_ENDPOINT = "https://huggingface.co"
_embedder_cache: dict[str, Any] = {}
_cache_lock = threading.Lock()


@lru_cache(maxsize=1)
def _raw_supported_local_models() -> tuple[dict[str, Any], ...]:
    try:
        from fastembed import TextEmbedding

        return tuple(TextEmbedding.list_supported_models())
    except Exception as exc:
        logger.warning("fastembed_list_models_failed", error=str(exc))
        return ()


def resolve_local_model(model: str) -> dict[str, Any]:
    name = model.strip()
    if name.lower().startswith("local/"):
        name = name[len("local/") :].strip()
    if not name:
        raise ValueError("本地模型名为空")

    candidates = _raw_supported_local_models()
    for m in candidates:
        if str(m.get("model", "")).lower() == name.lower():
            return _as_spec(m, name)
    lower = name.lower()
    for m in candidates:
        mid = str(m.get("model", "")).lower()
        if mid.startswith(lower) or lower in mid:
            return _as_spec(m, name)
    raise ValueError(f"不支持的本地嵌入模型: {model}")


def _as_spec(m: dict[str, Any], configured: str) -> dict[str, Any]:
    sources = m.get("sources") or {}
    hf_repo = sources.get("hf") or m.get("model", "")
    try:
        size_bytes = int(float(m.get("size_in_GB") or 0) * 1e9)
    except Exception:
        size_bytes = 0
    return {
        "configured": configured,
        "name": m.get("model", configured),
        "hf_repo": hf_repo,
        "model_file": m.get("model_file", "model_optimized.onnx"),
        "dim": int(m.get("dim") or 0),
        "size_gb": float(m.get("size_in_GB") or 0),
        "size_bytes": size_bytes,
        "description": str(m.get("description") or ""),
        "cache_dir": settings.fastembed_cache_dir,
    }


def _cache_repo_dir(hf_repo: str, cache_dir: str | None = None) -> str:
    base = cache_dir or settings.fastembed_cache_dir
    return os.path.join(base, "models--" + hf_repo.replace("/", "--"))


def is_local_model_ready(model: str, cache_dir: str | None = None) -> bool:
    try:
        spec = resolve_local_model(model)
    except Exception:
        return False
    repo_dir = _cache_repo_dir(spec["hf_repo"], cache_dir)
    snap_dir = os.path.join(repo_dir, "snapshots")
    if not os.path.isdir(snap_dir):
        return False
    try:
        for rev in os.listdir(snap_dir):
            fp = os.path.join(snap_dir, rev, spec["model_file"])
            if os.path.isfile(fp) and os.path.getsize(fp) > 0:
                return True
    except OSError:
        return False
    return False


def list_local_models() -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for m in _raw_supported_local_models():
        name = str(m.get("model") or "")
        if not name:
            continue
        spec = _as_spec(m, name)
        items.append(
            {
                "id": f"local/{name}",
                "name": name,
                "dim": spec["dim"],
                "size_gb": spec["size_gb"],
                "description": spec["description"],
                "cached": is_local_model_ready(name),
            }
        )
    items.sort(key=lambda x: (not x["cached"], x["size_gb"]))
    return items


def delete_local_model(model: str) -> bool:
    spec = resolve_local_model(model)
    repo_dir = _cache_repo_dir(spec["hf_repo"])
    with _cache_lock:
        _embedder_cache.pop(spec["name"], None)
    if os.path.isdir(repo_dir):
        shutil.rmtree(repo_dir, ignore_errors=True)
        return True
    return False


def download_local_model_sync(
    model: str,
    endpoint: str | None = None,
    on_progress: Callable[[float, str], None] | None = None,
) -> dict[str, Any]:
    """Download FastEmbed ONNX model with monotonic byte-level progress and Hub fallback."""
    os.environ["HF_HUB_DISABLE_XET"] = "1"
    spec = resolve_local_model(model)
    endpoints = []
    primary = (endpoint or settings.hf_endpoint or FALLBACK_ENDPOINT).rstrip("/")
    endpoints.append(primary)
    if FALLBACK_ENDPOINT not in endpoints:
        endpoints.append(FALLBACK_ENDPOINT)

    last_err: Exception | None = None
    best_ratio = 0.0
    lock = threading.Lock()

    def _emit(ratio: float, msg: str) -> None:
        nonlocal best_ratio
        with lock:
            if ratio > best_ratio:
                best_ratio = min(0.99, ratio)
            if on_progress:
                on_progress(best_ratio, msg)

    for idx, ep in enumerate(endpoints):
        try:
            if idx > 0:
                _emit(best_ratio, f"镜像下载失败，回退至官方 Hub ({ep}) ...")
            else:
                _emit(0.01, f"正在连接 {ep} 下载 {spec['name']} ...")

            prev_ep = os.environ.get("HF_ENDPOINT")
            os.environ["HF_ENDPOINT"] = ep
            try:
                from huggingface_hub import snapshot_download
                from tqdm import tqdm as base_tqdm

                class _ProgressTqdm(base_tqdm):
                    def __init__(self, *args: Any, **kwargs: Any) -> None:
                        kwargs["disable"] = False
                        super().__init__(*args, **kwargs)

                    def update(self, n: float | None = 1) -> bool | None:
                        res = super().update(n)
                        if self.total and self.total > 0:
                            ratio = self.n / self.total
                            _emit(ratio, f"下载中 {round(ratio * 100, 1)}%")
                        return res

                snapshot_download(
                    repo_id=spec["hf_repo"],
                    cache_dir=spec["cache_dir"],
                    tqdm_class=_ProgressTqdm,
                )
            finally:
                if prev_ep is None:
                    os.environ.pop("HF_ENDPOINT", None)
                else:
                    os.environ["HF_ENDPOINT"] = prev_ep

            # Verify via FastEmbed load
            from fastembed import TextEmbedding

            TextEmbedding(model_name=spec["name"], cache_dir=spec["cache_dir"])
            if on_progress:
                on_progress(1.0, f"模型 {spec['name']} 已就绪")
            return {"model": f"local/{spec['name']}", "dim": spec["dim"], "endpoint": ep}
        except Exception as exc:
            last_err = exc
            logger.warning("model_download_endpoint_failed", endpoint=ep, error=str(exc))

    raise RuntimeError(f"模型下载失败: {last_err}")


def get_embedding_status(cfg: dict[str, Any]) -> dict[str, Any]:
    provider = str(cfg.get("embedding_provider") or "openai").lower()
    model = str(cfg.get("embedding_model") or "").strip()
    if model.startswith("local/"):
        provider = "local"

    if not model:
        return {"provider": provider, "model": model, "ready": False, "reason": "empty_model"}

    if provider == "local":
        try:
            resolve_local_model(model)
        except ValueError:
            return {
                "provider": "local",
                "model": model,
                "ready": False,
                "reason": "unsupported_model",
            }
        ready = is_local_model_ready(model)
        return {
            "provider": "local",
            "model": model,
            "ready": ready,
            "reason": "" if ready else "not_downloaded",
        }

    api_key = str(cfg.get("embedding_api_key") or cfg.get("llm_api_key") or "").strip()
    ready = bool(api_key)
    return {
        "provider": provider,
        "model": model,
        "ready": ready,
        "reason": "" if ready else "no_api_key",
    }


def _get_local_embedder(model_name: str) -> Any:
    spec = resolve_local_model(model_name)
    with _cache_lock:
        if spec["name"] not in _embedder_cache:
            from fastembed import TextEmbedding

            _embedder_cache[spec["name"]] = TextEmbedding(
                model_name=spec["name"], cache_dir=spec["cache_dir"]
            )
        return _embedder_cache[spec["name"]]


def _embed_sync_local(texts: list[str], model_name: str) -> list[list[float]]:
    embedder = _get_local_embedder(model_name)
    return [vec.tolist() for vec in embedder.embed(texts)]


async def embed_texts(texts: list[str], cfg: dict[str, Any]) -> tuple[list[list[float]], int, str]:
    """Return (vectors, dimension, model_name)."""
    if not texts:
        return [], 0, str(cfg.get("embedding_model") or "")

    model = str(cfg.get("embedding_model") or "").strip()
    provider = str(cfg.get("embedding_provider") or "openai").lower()
    if model.startswith("local/"):
        provider = "local"

    if provider == "local":
        if not is_local_model_ready(model):
            raise RuntimeError(
                f"本地嵌入模型 {model} 尚未下载，请前往 管理后台 -> 智能体配置 -> 向量嵌入 下载"
            )
        vectors = await asyncio.to_thread(_embed_sync_local, texts, model)
        dim = len(vectors[0]) if vectors else 0
        return vectors, dim, model

    # Remote OpenAI-compatible embeddings
    api_key = str(cfg.get("embedding_api_key") or cfg.get("llm_api_key") or "").strip()
    base_url = str(cfg.get("embedding_api_base") or cfg.get("llm_api_base") or "").strip()
    if not api_key:
        raise RuntimeError("未配置远程嵌入 API Key，请前往智能体配置完成设置")

    from langchain_openai import OpenAIEmbeddings

    kwargs: dict[str, Any] = {"model": model, "api_key": api_key}
    if base_url:
        kwargs["base_url"] = base_url
    client = OpenAIEmbeddings(**kwargs)
    vectors = await client.aembed_documents(texts)
    dim = len(vectors[0]) if vectors else 0
    return vectors, dim, model


async def embed_query(query: str, cfg: dict[str, Any]) -> tuple[list[float], int, str]:
    vectors, dim, model = await embed_texts([query], cfg)
    return (vectors[0] if vectors else []), dim, model
