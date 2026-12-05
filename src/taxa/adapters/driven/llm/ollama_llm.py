"""LLM port implementation backed by a local Ollama server."""

from __future__ import annotations

import ipaddress
import json
from typing import Any
from urllib.parse import urlparse

import httpx

from taxa.domain.errors import InvalidLLMOutput, LLMUnavailable, RemoteLLMNotAllowed


def _is_loopback(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


class OllamaLLM:
    """Error messages never include prompts or model answers (statement content stays out)."""

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        allow_remote: bool = False,
        timeout: float = 120.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        parsed = urlparse(base_url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise RemoteLLMNotAllowed("LLM URL must be an http(s) URL")
        if not allow_remote and not _is_loopback(parsed.hostname):
            raise RemoteLLMNotAllowed(
                f"refusing non-local LLM host {parsed.hostname!r}; statements must stay on this "
                "machine (set TAXA_ALLOW_REMOTE_LLM=1 to override at your own risk)"
            )
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._client = httpx.Client(timeout=timeout, transport=transport)

    def generate_json(self, *, system: str, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        payload = {
            "model": self._model,
            "stream": False,
            "format": schema,
            "options": {"temperature": 0},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
        }
        try:
            response = self._client.post(f"{self._base_url}/api/chat", json=payload)
        except httpx.TimeoutException:
            raise LLMUnavailable(
                f"Ollama at {self._base_url} timed out; is the model loaded? (try: ollama serve)"
            ) from None
        except httpx.HTTPError:
            raise LLMUnavailable(
                f"cannot reach Ollama at {self._base_url}; start it with: ollama serve"
            ) from None

        if response.status_code == 404:
            raise LLMUnavailable(f"model not found; run: ollama pull {self._model}")
        if response.status_code >= 300:
            raise LLMUnavailable(f"Ollama answered with HTTP {response.status_code}")
        return self._extract(response)

    @staticmethod
    def _extract(response: httpx.Response) -> dict[str, Any]:
        try:
            content = response.json()["message"]["content"]
            parsed = json.loads(content)
        except (ValueError, KeyError, TypeError):
            raise InvalidLLMOutput("the model did not return valid JSON") from None
        if not isinstance(parsed, dict):
            raise InvalidLLMOutput("the model did not return a JSON object")
        return parsed
