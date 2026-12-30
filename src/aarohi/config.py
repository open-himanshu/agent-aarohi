"""Validated application configuration for Agent Aarohi.

Configuration precedence: process environment > project .env file > safe defaults.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

_VALID_ENVIRONMENTS = {"development", "test", "production"}
_VALID_LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}


class ConfigurationError(ValueError):
    """Raised when application configuration is invalid."""


def _load_dotenv(path: Path) -> None:
    """Load simple KEY=VALUE entries without overriding existing environment values."""
    if not path.is_file():
        return

    for line_number, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise ConfigurationError(f"Invalid .env entry at line {line_number}: expected KEY=VALUE")
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not key or not key.replace("_", "").isalnum() or key[0].isdigit():
            raise ConfigurationError(f"Invalid .env key at line {line_number}")
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        os.environ.setdefault(key, value)


@dataclass(frozen=True, slots=True)
class Settings:
    """Immutable, validated settings used by the application."""

    environment: str
    log_level: str
    home: Path
    workspace: Path
    llm_provider: str = "ollama"
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "mistral:latest"
    ollama_keep_alive: str = "2m"
    ollama_timeout_seconds: float = 120.0
    ollama_context_window: int = 4096
    ollama_max_output_tokens: int = 1200

    @property
    def database_path(self) -> Path:
        return self.home / "storage" / "aarohi.db"

    @property
    def log_dir(self) -> Path:
        return self.home / "logs"


def _discover_project_root() -> Path:
    """Find the source checkout root; fall back to the current directory when installed."""
    package_root = Path(__file__).resolve().parents[2]
    if (package_root / "pyproject.toml").is_file():
        return package_root
    return Path.cwd().resolve()


def load_settings(*, project_root: Path | None = None, load_env_file: bool = True) -> Settings:
    """Load settings from environment, optional project .env, and safe defaults."""
    root = (project_root or _discover_project_root()).expanduser().resolve()
    if load_env_file:
        _load_dotenv(root / ".env")

    environment = os.environ.get("AAROHI_ENV", "development").strip().lower()
    log_level = os.environ.get("AAROHI_LOG_LEVEL", "INFO").strip().upper()
    home_value = os.environ.get("AAROHI_HOME", str(root)).strip()
    workspace_value = os.environ.get("AAROHI_WORKSPACE", "").strip()
    llm_provider = os.environ.get("AAROHI_LLM_PROVIDER", "ollama").strip().lower()
    ollama_url = os.environ.get("AAROHI_OLLAMA_URL", "http://127.0.0.1:11434").strip()
    ollama_model = os.environ.get("AAROHI_OLLAMA_MODEL", "mistral:latest").strip()
    ollama_keep_alive = os.environ.get("AAROHI_OLLAMA_KEEP_ALIVE", "2m").strip()
    try:
        ollama_timeout = float(os.environ.get("AAROHI_OLLAMA_TIMEOUT", "120"))
        ollama_context = int(os.environ.get("AAROHI_OLLAMA_CONTEXT", "4096"))
        ollama_output = int(os.environ.get("AAROHI_OLLAMA_MAX_OUTPUT", "1200"))
    except ValueError as exc:
        raise ConfigurationError("Ollama limits must be numeric") from exc

    if llm_provider not in {"ollama", "disabled"}:
        raise ConfigurationError("AAROHI_LLM_PROVIDER must be ollama or disabled")
    if not ollama_model or len(ollama_model) > 128:
        raise ConfigurationError("AAROHI_OLLAMA_MODEL must contain 1 to 128 characters")
    if ollama_keep_alive != "0" and not re.fullmatch(r"\d+[smh]", ollama_keep_alive):
        raise ConfigurationError("AAROHI_OLLAMA_KEEP_ALIVE must be 0 or a duration such as 2m")
    if not 1 <= ollama_timeout <= 300:
        raise ConfigurationError("AAROHI_OLLAMA_TIMEOUT must be between 1 and 300")
    if not 1024 <= ollama_context <= 32768:
        raise ConfigurationError("AAROHI_OLLAMA_CONTEXT must be between 1024 and 32768")
    if not 128 <= ollama_output <= 8192:
        raise ConfigurationError("AAROHI_OLLAMA_MAX_OUTPUT must be between 128 and 8192")

    if environment not in _VALID_ENVIRONMENTS:
        allowed = ", ".join(sorted(_VALID_ENVIRONMENTS))
        raise ConfigurationError(f"AAROHI_ENV must be one of: {allowed}")
    if log_level not in _VALID_LOG_LEVELS:
        allowed = ", ".join(sorted(_VALID_LOG_LEVELS))
        raise ConfigurationError(f"AAROHI_LOG_LEVEL must be one of: {allowed}")
    if not home_value:
        raise ConfigurationError("AAROHI_HOME cannot be empty")

    home = Path(home_value).expanduser().resolve()
    workspace = Path(workspace_value).expanduser() if workspace_value else home / "workspace"
    if not workspace.is_absolute():
        workspace = home / workspace
    return Settings(
        environment=environment,
        log_level=log_level,
        home=home,
        workspace=workspace.resolve(),
        llm_provider=llm_provider,
        ollama_url=ollama_url,
        ollama_model=ollama_model,
        ollama_keep_alive=ollama_keep_alive,
        ollama_timeout_seconds=ollama_timeout,
        ollama_context_window=ollama_context,
        ollama_max_output_tokens=ollama_output,
    )
