"""OpenAI-compatible LLM Gateway client for POPO operational copilots."""

from __future__ import annotations

import os
from dataclasses import dataclass

import httpx

DEFAULT_LLM_BASE_URL = "https://gateway.aitestbed.kr/v1"
DEFAULT_LLM_MODEL = "claude-sonnet-5-5"


@dataclass(frozen=True)
class LlmCompletionResult:
    content: str
    source_mode: str  # "live" | "fallback"
    model: str


class LlmGatewayClient:
    """Calls an OpenAI-compatible /chat/completions endpoint with deterministic fallback."""

    def __init__(
        self,
        *,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        transport: httpx.BaseTransport | None = None,
        timeout_seconds: float = 20.0,
    ):
        self.base_url = (
            base_url or os.environ.get("POPO_LLM_BASE_URL", "").strip() or DEFAULT_LLM_BASE_URL
        ).rstrip("/")
        self.api_key = api_key if api_key is not None else os.environ.get("POPO_LLM_API_KEY", "").strip()
        self.model = model or os.environ.get("POPO_LLM_MODEL", "").strip() or DEFAULT_LLM_MODEL
        self._transport = transport
        self._timeout = timeout_seconds

    def is_configured(self) -> bool:
        return bool(self.api_key)

    def complete(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        fallback_text: str,
        temperature: float = 0.2,
    ) -> LlmCompletionResult:
        if not self.api_key:
            return LlmCompletionResult(
                content=fallback_text,
                source_mode="fallback",
                model=self.model,
            )

        url = f"{self.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "temperature": temperature,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }

        for _attempt in range(2):
            try:
                with httpx.Client(timeout=self._timeout, transport=self._transport) as client:
                    response = client.post(url, headers=headers, json=payload)
                    response.raise_for_status()
                    data = response.json()
                choices = data.get("choices") or []
                if choices:
                    message = choices[0].get("message") or {}
                    content = str(message.get("content") or "").strip()
                    if content:
                        return LlmCompletionResult(
                            content=content,
                            source_mode="live",
                            model=str(data.get("model") or self.model),
                        )
            except Exception:
                continue

        return LlmCompletionResult(
            content=fallback_text,
            source_mode="fallback",
            model=self.model,
        )
