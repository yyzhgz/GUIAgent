"""Model client factories."""

from __future__ import annotations

import os
from typing import Any

from mobile_agent.models.base import BaseLLMClient, BaseVLMClient
from mobile_agent.models.deepseek_client import DeepSeekClient
from mobile_agent.models.mock_client import MockLLMClient
from mobile_agent.models.qwen_vl_client import QwenVLClient


def build_llm_client(config: dict[str, Any] | None = None) -> BaseLLMClient:
    llm_config = config or {}
    provider = llm_config.get("provider", "deepseek")
    enabled = bool(llm_config.get("enabled", True))
    fallback_to_mock = bool(llm_config.get("fallback_to_mock", True))
    if not enabled:
        return MockLLMClient()

    if provider == "deepseek":
        api_key_env = llm_config.get("api_key_env", "DEEPSEEK_API_KEY")
        configured_api_key = llm_config.get("api_key")
        if not configured_api_key and isinstance(api_key_env, str) and api_key_env.startswith(("sk-", "sk_")):
            configured_api_key = api_key_env
        client = DeepSeekClient(
            api_key=configured_api_key or os.getenv(api_key_env),
            base_url=llm_config.get("base_url", "https://api.deepseek.com/v1"),
            model=llm_config.get("model", "deepseek-chat"),
            timeout_seconds=int(llm_config.get("timeout_seconds", 30)),
            max_retries=int(llm_config.get("max_retries", 3)),
            retry_backoff_seconds=float(llm_config.get("retry_backoff_seconds", 1.0)),
        )
        if client.is_available() or not fallback_to_mock:
            return client

    return MockLLMClient()


def build_vlm_client(config: dict[str, Any] | None = None) -> BaseVLMClient | None:
    """Return a VLM client only when explicitly enabled and configured.

    Unlike the LLM factory, there is no mock fallback here: VLM grounding is
    an optional fallback path (see grounding/vlm_grounder.py), not something
    the agent depends on to stay runnable. Returning None means "skip VLM".
    """
    vlm_config = config or {}
    if not bool(vlm_config.get("enabled", False)):
        return None

    provider = vlm_config.get("provider", "qwen_vl")
    if provider != "qwen_vl":
        return None

    api_key_env = vlm_config.get("api_key_env", "QWEN_API_KEY")
    configured_api_key = vlm_config.get("api_key")
    if not configured_api_key and isinstance(api_key_env, str) and api_key_env.startswith(("sk-", "sk_")):
        configured_api_key = api_key_env
    client = QwenVLClient(
        api_key=configured_api_key or os.getenv(api_key_env),
        base_url=vlm_config.get("base_url") or "https://dashscope.aliyuncs.com/compatible-mode/v1",
        model=vlm_config.get("model", "qwen-vl-plus"),
        timeout_seconds=int(vlm_config.get("timeout_seconds", 30)),
    )
    return client if client.is_available() else None
