"""LLM port implementation backed by a local Ollama server."""

from __future__ import annotations

import ipaddress
import json
import logging
import time
from typing import Any
from urllib.parse import urlparse

import httpx

from taxa.domain.errors import InvalidLLMOutput, LLMUnavailable, RemoteLLMNotAllowed

logger = logging.getLogger(__name__)


def _is_loopback(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _elapsed_ms(started: float) -> int:
    return round((time.perf_counter() - started) * 1000)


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
        logger.debug("ollama client ready: model=%s", model)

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
        started = time.perf_counter()
        try:
            response = self._client.post(f"{self._base_url}/api/chat", json=payload)
        except httpx.TimeoutException:
            logger.warning("ollama request timed out after %d ms", _elapsed_ms(started))
            raise LLMUnavailable(
                f"Ollama at {self._base_url} timed out; is the model loaded? (try: ollama serve)"
            ) from None
        except httpx.HTTPError:
            logger.warning("ollama is not reachable")
            raise LLMUnavailable(
                f"cannot reach Ollama at {self._base_url}; start it with: ollama serve"
            ) from None

        logger.debug(
            "ollama answered: model=%s status=%d prompt_chars=%d elapsed_ms=%d",
            self._model,
            response.status_code,
            len(prompt),
            _elapsed_ms(started),
        )
        if response.status_code == 404:
            logger.warning("ollama model %s not found", self._model)
            raise LLMUnavailable(f"model not found; run: ollama pull {self._model}")
        if response.status_code >= 300:
            logger.warning("ollama answered with HTTP %d", response.status_code)
            raise LLMUnavailable(f"Ollama answered with HTTP {response.status_code}")
        return self._extract(response)

    @staticmethod
    def _extract(response: httpx.Response) -> dict[str, Any]:
        try:
            content = response.json()["message"]["content"]
            parsed = json.loads(content)
        except (ValueError, KeyError, TypeError):
            logger.warning("ollama returned invalid JSON")
            raise InvalidLLMOutput("the model did not return valid JSON") from None
        if not isinstance(parsed, dict):
            logger.warning("ollama returned JSON that is not an object")
            raise InvalidLLMOutput("the model did not return a JSON object")
        return parsed
