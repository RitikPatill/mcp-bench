import pytest

from mcp_bench.config import get_config


def test_config_loads_from_env(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    config = get_config()
    assert config.anthropic_api_key == "sk-test"


def test_config_raises_without_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(EnvironmentError, match="ANTHROPIC_API_KEY is not set"):
        get_config()
