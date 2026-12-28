"""Unified chat model factory powered by LangChain 1.x init_chat_model."""

from __future__ import annotations

from typing import Any

from langchain.chat_models import init_chat_model
from langchain_core.language_models.chat_models import BaseChatModel

from app.core.config import settings


def build_chat_model(cfg: dict[str, Any], *, streaming: bool = True) -> BaseChatModel:
    provider = str(cfg.get("llm_provider") or settings.llm_provider or "openai").lower().strip()
    model = str(cfg.get("llm_model") or settings.llm_model or "gpt-4o-mini").strip()
    api_key = str(cfg.get("llm_api_key") or settings.llm_api_key or "").strip()
    api_base = str(cfg.get("llm_api_base") or settings.llm_api_base or "").strip()
    temperature = float(
        cfg.get("llm_temperature") if cfg.get("llm_temperature") is not None else settings.llm_temperature
    )
    max_tokens = int(cfg.get("llm_max_tokens") or settings.llm_max_tokens or 4096)

    if provider == "anthropic":
        kwargs: dict[str, Any] = {
            "model": model,
            "model_provider": "anthropic",
            "temperature": temperature,
            "max_tokens": max_tokens,
            "streaming": streaming,
        }
        if api_key:
            kwargs["api_key"] = api_key
        if api_base and "api.openai.com" not in api_base:
            kwargs["base_url"] = api_base
        return init_chat_model(**kwargs)

    if provider == "ollama":
        base_url = (api_base or "http://localhost:11434").replace("/v1", "")
        return init_chat_model(
            model=model,
            model_provider="ollama",
            base_url=base_url,
            temperature=temperature,
        )

    # OpenAI, DeepSeek, OpenRouter, or any OpenAI-compatible gateway
    if provider == "openrouter" and (not api_base or "api.openai.com" in api_base):
        api_base = "https://openrouter.ai/api/v1"

    kwargs = {
        "model": model,
        "model_provider": "openai",
        "temperature": temperature,
        "max_tokens": max_tokens,
        "streaming": streaming,
        "stream_usage": True,
    }
    if api_key:
        kwargs["api_key"] = api_key
    if api_base:
        kwargs["base_url"] = api_base
    if provider == "openrouter" or "openrouter.ai" in api_base:
        kwargs["default_headers"] = {
            "HTTP-Referer": "https://enterprise-ai-assistant.local",
            "X-Title": "Enterprise AI Knowledge Assistant",
        }
    return init_chat_model(**kwargs)
