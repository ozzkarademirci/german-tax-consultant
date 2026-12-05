# 10 – Ollama LLM adapter

Implements the `LLM` port against a local [Ollama](https://ollama.com). The core only knows `generate_json(system, prompt, schema) -> dict`.

## Acceptance criteria
- AC-10.1 One `POST <base>/api/chat` with `model`, `stream: false`, `format` = the JSON schema, `options.temperature = 0` and messages `[system, user]`.
- AC-10.2 The JSON object in `message.content` is returned as a dict.
- AC-10.3 Content that is not JSON, or JSON that is not an object, raises `InvalidLLMOutput`.
- AC-10.4 Connection errors and timeouts raise `LLMUnavailable` with a hint to start Ollama (`ollama serve`).
- AC-10.5 HTTP 404 raises `LLMUnavailable` hinting `ollama pull <model>`; other non-2xx statuses raise `LLMUnavailable` with the status code.
- AC-10.6 Loopback URLs (`localhost`, `127.0.0.0/8`, `::1`) are accepted; any other host raises `RemoteLLMNotAllowed` unless remote use is explicitly allowed.
- AC-10.7 Error messages never contain the prompt or the model's answer (statement content stays out of logs).
