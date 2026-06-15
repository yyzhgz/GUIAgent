"""Model client factories."""

from __future__ import annotations

import os
from typing import Any

from mobile_agent.models.base import BaseLLMClient
from mobile_agent.models.deepseek_client import DeepSeekClient
from mobile_agent.models.mock_client import MockLLMClient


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
        )
        if client.is_available() or not fallback_to_mock:
            return client

    return MockLLMClient()
