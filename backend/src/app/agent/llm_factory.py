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
    raw_top_p = cfg.get("llm_top_p")
    top_p: float | None = None
    if raw_top_p is not None and raw_top_p != "":
        try:
            cand_top_p = float(raw_top_p)
            if 0.0 < cand_top_p <= 1.0:
                top_p = cand_top_p
        except (TypeError, ValueError):
            top_p = None
    raw_pres = cfg.get("llm_presence_penalty")
    raw_freq = cfg.get("llm_frequency_penalty")
    response_format = str(cfg.get("llm_response_format") or "text").strip().lower()
    json_schema = cfg.get("llm_json_schema")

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
        ollama_kwargs: dict[str, Any] = {
            "model": model,
            "model_provider": "ollama",
            "base_url": base_url,
            "temperature": temperature,
        }
        if response_format in ("json_object", "json_schema"):
            ollama_kwargs["format"] = "json"
        return init_chat_model(**ollama_kwargs)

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
    if top_p is not None and top_p < 1.0:
        kwargs["top_p"] = top_p
    if raw_pres is not None and raw_pres != "":
        try:
            pres_val = max(-2.0, min(2.0, float(raw_pres)))
            if pres_val != 0.0:
                kwargs["presence_penalty"] = pres_val
        except (TypeError, ValueError):
            pass
    if raw_freq is not None and raw_freq != "":
        try:
            freq_val = max(-2.0, min(2.0, float(raw_freq)))
            if freq_val != 0.0:
                kwargs["frequency_penalty"] = freq_val
        except (TypeError, ValueError):
            pass

    model_kwargs: dict[str, Any] = {}
    if response_format == "json_object":
        model_kwargs["response_format"] = {"type": "json_object"}
    elif response_format == "json_schema" and isinstance(json_schema, dict) and json_schema:
        if "schema" in json_schema and isinstance(json_schema.get("schema"), dict):
            schema_name = str(json_schema.get("name") or "structured_output").strip()[:64] or "structured_output"
            schema_obj = json_schema["schema"]
        else:
            schema_name = "structured_output"
            schema_obj = json_schema
        model_kwargs["response_format"] = {
            "type": "json_schema",
            "json_schema": {
                "name": schema_name,
                "strict": False,
                "schema": schema_obj,
            },
        }
    if model_kwargs:
        kwargs["model_kwargs"] = model_kwargs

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
