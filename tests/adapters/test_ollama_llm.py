from __future__ import annotations

import json
import logging

import httpx
import pytest

from taxa.adapters.driven.llm.ollama_llm import OllamaLLM
from taxa.domain.errors import InvalidLLMOutput, LLMUnavailable, RemoteLLMNotAllowed

SCHEMA = {"type": "object", "properties": {"x": {"type": "integer"}}}
SECRET_PROMPT = "Muster Versicherung AG Beitrag 12,90"


def make(
    handler: httpx.MockTransport | None = None,
    base_url: str = "http://localhost:11434",
    **kwargs: object,
) -> OllamaLLM:
    return OllamaLLM(
        base_url=base_url,
        model="qwen2.5:7b",
        transport=handler,
        **kwargs,  # type: ignore[arg-type]
    )


def answering(content: str, status: int = 200) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json={"message": {"role": "assistant", "content": content}})

    return httpx.MockTransport(handler)


def test_ac10_1_request_shape() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"message": {"content": "{}"}})

    make(httpx.MockTransport(handler)).generate_json(system="SYS", prompt="USER", schema=SCHEMA)

    (request,) = seen
    assert request.method == "POST"
    assert str(request.url) == "http://localhost:11434/api/chat"
    body = json.loads(request.content)
    assert body["model"] == "qwen2.5:7b"
    assert body["stream"] is False
    assert body["format"] == SCHEMA
    assert body["options"]["temperature"] == 0
    assert body["messages"] == [
        {"role": "system", "content": "SYS"},
        {"role": "user", "content": "USER"},
    ]


def test_ac10_1_trailing_slash_in_base_url_is_fine() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(200, json={"message": {"content": "{}"}})

    make(httpx.MockTransport(handler), base_url="http://localhost:11434/").generate_json(
        system="s", prompt="p", schema=SCHEMA
    )

    assert seen == ["http://localhost:11434/api/chat"]


def test_ac10_2_returns_parsed_object() -> None:
    result = make(answering('{"x": 3, "y": [1, 2]}')).generate_json(
        system="s", prompt="p", schema=SCHEMA
    )

    assert result == {"x": 3, "y": [1, 2]}


@pytest.mark.parametrize("content", ["not json", "", "[1, 2]", '"text"', "42", "{broken"])
def test_ac10_3_non_object_json_is_invalid_output(content: str) -> None:
    with pytest.raises(InvalidLLMOutput):
        make(answering(content)).generate_json(system="s", prompt="p", schema=SCHEMA)


def test_ac10_3_response_without_message_is_invalid_output() -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={"oops": True}))

    with pytest.raises(InvalidLLMOutput):
        make(transport).generate_json(system="s", prompt="p", schema=SCHEMA)


def test_ac10_3_non_json_http_body_is_invalid_output() -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text="<html>"))

    with pytest.raises(InvalidLLMOutput):
        make(transport).generate_json(system="s", prompt="p", schema=SCHEMA)


@pytest.mark.parametrize("error", [httpx.ConnectError("refused"), httpx.ReadTimeout("slow")])
def test_ac10_4_connection_problems_hint_to_start_ollama(error: Exception) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise error

    with pytest.raises(LLMUnavailable, match="ollama serve"):
        make(httpx.MockTransport(handler)).generate_json(system="s", prompt="p", schema=SCHEMA)


def test_ac10_5_404_hints_to_pull_the_model() -> None:
    transport = httpx.MockTransport(
        lambda r: httpx.Response(404, json={"error": "model not found"})
    )

    with pytest.raises(LLMUnavailable, match=r"ollama pull qwen2\.5:7b"):
        make(transport).generate_json(system="s", prompt="p", schema=SCHEMA)


def test_ac10_5_other_errors_include_status_code() -> None:
    transport = httpx.MockTransport(lambda r: httpx.Response(500, text="boom"))

    with pytest.raises(LLMUnavailable, match="500"):
        make(transport).generate_json(system="s", prompt="p", schema=SCHEMA)


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:11434",
        "http://LOCALHOST:11434",
        "http://127.0.0.1:11434",
        "http://127.5.4.3:11434",
        "http://[::1]:11434",
    ],
)
def test_ac10_6_loopback_urls_are_accepted(url: str) -> None:
    make(base_url=url)


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com:11434",
        "http://192.168.1.20:11434",
        "http://10.0.0.5",
        "https://llm.internal.corp",
        "http://localhost.evil.com:11434",
        "http://0.0.0.0:11434",
    ],
)
def test_ac10_6_and_ac00_5_remote_urls_are_rejected_by_default(url: str) -> None:
    with pytest.raises(RemoteLLMNotAllowed):
        make(base_url=url)


def test_ac10_6_and_ac00_5_remote_allowed_with_explicit_opt_in() -> None:
    make(base_url="http://192.168.1.20:11434", allow_remote=True)


def test_ac10_6_non_http_scheme_is_rejected() -> None:
    with pytest.raises(RemoteLLMNotAllowed):
        make(base_url="file:///etc/passwd")


def test_ac10_7_errors_never_contain_prompt_or_answer() -> None:
    def failing(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"cannot connect while sending {SECRET_PROMPT}")

    cases = [
        (httpx.MockTransport(failing), LLMUnavailable),
        (answering(f"garbage {SECRET_PROMPT}"), InvalidLLMOutput),
        (answering(f'["{SECRET_PROMPT}"]'), InvalidLLMOutput),
        (httpx.MockTransport(lambda r: httpx.Response(500, text=SECRET_PROMPT)), LLMUnavailable),
    ]
    for transport, expected in cases:
        with pytest.raises(expected) as excinfo:
            make(transport).generate_json(system="s", prompt=SECRET_PROMPT, schema=SCHEMA)
        assert "Muster" not in str(excinfo.value)
        assert "12,90" not in str(excinfo.value)


def test_ac00_13_ollama_calls_are_logged_without_content(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.DEBUG, logger="taxa"):
        make(answering('{"x": 1}')).generate_json(system="s", prompt=SECRET_PROMPT, schema=SCHEMA)

    text = caplog.text
    assert "status=200" in text and f"prompt_chars={len(SECRET_PROMPT)}" in text
    assert "elapsed_ms=" in text and "model=qwen2.5:7b" in text
    assert "Muster" not in text and "12,90" not in text


def test_ac00_13_ollama_failures_are_logged_as_warnings_without_content(
    caplog: pytest.LogCaptureFixture,
) -> None:
    def failing(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"cannot connect while sending {SECRET_PROMPT}")

    transports = [
        httpx.MockTransport(failing),
        httpx.MockTransport(lambda r: httpx.Response(404, text=SECRET_PROMPT)),
        httpx.MockTransport(lambda r: httpx.Response(500, text=SECRET_PROMPT)),
        answering(f"garbage {SECRET_PROMPT}"),
    ]
    with caplog.at_level(logging.DEBUG, logger="taxa"):
        for transport in transports:
            with pytest.raises((LLMUnavailable, InvalidLLMOutput)):
                make(transport).generate_json(system="s", prompt=SECRET_PROMPT, schema=SCHEMA)

    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert warnings == [
        "ollama is not reachable",
        "ollama model qwen2.5:7b not found",
        "ollama answered with HTTP 500",
        "ollama returned invalid JSON",
    ]
    assert "Muster" not in caplog.text and "12,90" not in caplog.text
