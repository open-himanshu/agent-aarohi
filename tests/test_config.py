"""Tests for validated application configuration."""
import pytest

from aarohi.config import ConfigurationError, load_settings


def test_defaults_are_safe_and_use_project_root(tmp_path, monkeypatch):
    monkeypatch.delenv("AAROHI_ENV", raising=False)
    monkeypatch.delenv("AAROHI_LOG_LEVEL", raising=False)
    monkeypatch.delenv("AAROHI_HOME", raising=False)
    monkeypatch.delenv("AAROHI_WORKSPACE", raising=False)

    settings = load_settings(project_root=tmp_path, load_env_file=False)

    assert settings.environment == "development"
    assert settings.log_level == "INFO"
    assert settings.home == tmp_path.resolve()
    assert settings.database_path == tmp_path.resolve() / "storage" / "aarohi.db"


def test_environment_values_override_dotenv(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text("AAROHI_ENV=test\nAAROHI_LOG_LEVEL=DEBUG\n", encoding="utf-8")
    monkeypatch.setenv("AAROHI_ENV", "production")
    monkeypatch.delenv("AAROHI_LOG_LEVEL", raising=False)

    settings = load_settings(project_root=tmp_path)

    assert settings.environment == "production"
    assert settings.log_level == "DEBUG"


def test_invalid_environment_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setenv("AAROHI_ENV", "prod-ish")

    with pytest.raises(ConfigurationError, match="AAROHI_ENV"):
        load_settings(project_root=tmp_path, load_env_file=False)


def test_invalid_log_level_is_rejected(tmp_path, monkeypatch):
    monkeypatch.delenv("AAROHI_ENV", raising=False)
    monkeypatch.setenv("AAROHI_LOG_LEVEL", "TRACE")

    with pytest.raises(ConfigurationError, match="AAROHI_LOG_LEVEL"):
        load_settings(project_root=tmp_path, load_env_file=False)


def test_dotenv_does_not_override_existing_environment(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text("AAROHI_LOG_LEVEL=ERROR\n", encoding="utf-8")
    monkeypatch.setenv("AAROHI_LOG_LEVEL", "WARNING")
    monkeypatch.delenv("AAROHI_ENV", raising=False)

    settings = load_settings(project_root=tmp_path)

    assert settings.log_level == "WARNING"


def test_default_home_is_independent_of_working_directory(tmp_path, monkeypatch):
    from aarohi import config

    monkeypatch.delenv("AAROHI_HOME", raising=False)
    monkeypatch.delenv("AAROHI_ENV", raising=False)
    monkeypatch.delenv("AAROHI_LOG_LEVEL", raising=False)
    monkeypatch.chdir(tmp_path)

    expected_root = config.Path(config.__file__).resolve().parents[2]
    if (expected_root / "pyproject.toml").is_file():
        assert config.load_settings(load_env_file=False).home == expected_root
    else:
        assert config.load_settings(load_env_file=False).home == tmp_path.resolve()


def test_workspace_defaults_under_home_and_can_be_overridden(tmp_path, monkeypatch):
    monkeypatch.delenv("AAROHI_WORKSPACE", raising=False)
    monkeypatch.setenv("AAROHI_HOME", str(tmp_path / "agent-home"))
    default = load_settings(project_root=tmp_path, load_env_file=False)
    assert default.workspace == (tmp_path / "agent-home" / "workspace").resolve()

    custom = tmp_path / "custom-workspace"
    monkeypatch.setenv("AAROHI_WORKSPACE", str(custom))
    overridden = load_settings(project_root=tmp_path, load_env_file=False)
    assert overridden.workspace == custom.resolve()


def test_relative_workspace_override_is_resolved_under_home(tmp_path, monkeypatch):
    monkeypatch.setenv("AAROHI_HOME", str(tmp_path / "agent-home"))
    monkeypatch.setenv("AAROHI_WORKSPACE", "projects/allowed")
    settings = load_settings(project_root=tmp_path, load_env_file=False)
    assert settings.workspace == (tmp_path / "agent-home" / "projects" / "allowed").resolve()


def test_local_provider_defaults_and_can_be_disabled(tmp_path, monkeypatch):
    for key in (
        "AAROHI_LLM_PROVIDER", "AAROHI_OLLAMA_URL", "AAROHI_OLLAMA_MODEL",
        "AAROHI_OLLAMA_KEEP_ALIVE", "AAROHI_OLLAMA_TIMEOUT",
        "AAROHI_OLLAMA_CONTEXT", "AAROHI_OLLAMA_MAX_OUTPUT",
    ):
        monkeypatch.delenv(key, raising=False)
    settings = load_settings(project_root=tmp_path, load_env_file=False)
    assert settings.llm_provider == "ollama"
    assert settings.ollama_model == "mistral:latest"
    assert settings.ollama_keep_alive == "2m"
    assert settings.ollama_context_window == 4096
    monkeypatch.setenv("AAROHI_LLM_PROVIDER", "disabled")
    assert load_settings(project_root=tmp_path, load_env_file=False).llm_provider == "disabled"


def test_invalid_provider_and_ollama_limits_are_rejected(tmp_path, monkeypatch):
    monkeypatch.setenv("AAROHI_LLM_PROVIDER", "paid-cloud")
    with pytest.raises(ConfigurationError, match="AAROHI_LLM_PROVIDER"):
        load_settings(project_root=tmp_path, load_env_file=False)
    monkeypatch.setenv("AAROHI_LLM_PROVIDER", "ollama")
    monkeypatch.setenv("AAROHI_OLLAMA_CONTEXT", "256")
    with pytest.raises(ConfigurationError, match="AAROHI_OLLAMA_CONTEXT"):
        load_settings(project_root=tmp_path, load_env_file=False)


def test_invalid_ollama_keep_alive_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setenv("AAROHI_OLLAMA_KEEP_ALIVE", "forever")
    with pytest.raises(ConfigurationError, match="AAROHI_OLLAMA_KEEP_ALIVE"):
        load_settings(project_root=tmp_path, load_env_file=False)
