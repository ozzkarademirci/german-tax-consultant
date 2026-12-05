from pathlib import Path

import pytest

from taxa.config import load_settings


def test_ac09_7_env_overrides_default() -> None:
    settings = load_settings(env={"TAXA_DATA_DIR": "/tmp/custom"}, home=Path("/home/x"))

    assert settings.data_dir == Path("/tmp/custom")


def test_ac09_7_default_is_hidden_dir_in_home() -> None:
    settings = load_settings(env={}, home=Path("/home/x"))

    assert settings.data_dir == Path("/home/x/.german-tax-consultant")


def test_ac09_7_empty_env_value_falls_back_to_default() -> None:
    settings = load_settings(env={"TAXA_DATA_DIR": ""}, home=Path("/home/x"))

    assert settings.data_dir == Path("/home/x/.german-tax-consultant")


def test_ac09_14_llm_defaults() -> None:
    settings = load_settings(env={}, home=Path("/home/x"))

    assert settings.ollama_url == "http://localhost:11434"
    assert settings.text_model == "qwen2.5:7b"
    assert settings.allow_remote_llm is False


def test_ac09_14_llm_env_overrides() -> None:
    settings = load_settings(
        env={
            "TAXA_OLLAMA_URL": "http://127.0.0.1:9999",
            "TAXA_TEXT_MODEL": "qwen2.5:14b",
            "TAXA_ALLOW_REMOTE_LLM": "1",
        },
        home=Path("/home/x"),
    )

    assert settings.ollama_url == "http://127.0.0.1:9999"
    assert settings.text_model == "qwen2.5:14b"
    assert settings.allow_remote_llm is True


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("1", True),
        ("true", True),
        ("YES", True),
        ("0", False),
        ("", False),
        ("no", False),
        ("maybe", False),
    ],
)
def test_ac09_14_allow_remote_flag_parsing(value: str, expected: bool) -> None:
    settings = load_settings(env={"TAXA_ALLOW_REMOTE_LLM": value}, home=Path("/home/x"))

    assert settings.allow_remote_llm is expected
