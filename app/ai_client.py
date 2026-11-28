"""HTTP client for the popo-ai inference service (localhost). Failures never turn into a normal result."""

from typing import Any

import httpx

DEFAULT_AI_URL = "http://127.0.0.1:8000"
TIMEOUT_SECONDS = 0.5


class AiUnavailable(Exception):
    """popo-ai could not produce a judgment. Callers must record this state, not NORMAL."""


class AiClient:
    def __init__(self, base_url: str = DEFAULT_AI_URL, transport: httpx.AsyncBaseTransport | None = None):
        self._client = httpx.AsyncClient(base_url=base_url, timeout=TIMEOUT_SECONDS, transport=transport)

    async def predict(self, packet: dict[str, Any]) -> dict[str, Any]:
        try:
            response = await self._client.post("/predict", json=packet)
        except httpx.HTTPError:
            raise AiUnavailable("popo-ai request failed") from None
        if response.status_code == 422:
            raise ValueError("popo-ai rejected the input schema")
        if response.status_code != 200:
            raise AiUnavailable("popo-ai returned an error status")
        try:
            return response.json()
        except ValueError:
            raise AiUnavailable("popo-ai returned a non-JSON body") from None

    async def aclose(self) -> None:
        await self._client.aclose()
