"""Load settings only when requested; never search parent directories."""

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

REPOSITORY_ROOT = Path(__file__).resolve().parent.parent


class ConfigurationError(Exception):
    """Required server configuration is missing or invalid."""


@dataclass(frozen=True)
class Settings:
    api_key: str = field(repr=False)
    model: str


def load_settings() -> Settings:
    env_path = REPOSITORY_ROOT / ".env"
    if env_path.is_symlink():
        raise ConfigurationError("The configuration file must not be a symlink.")
    load_dotenv(env_path, override=False)
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    model = os.getenv("GEMINI_MODEL", "").strip()
    if not api_key or not model:
        raise ConfigurationError("Set GEMINI_API_KEY and GEMINI_MODEL on the server.")
    if len(model) > 150 or not all(c.isalnum() or c in "-._/" for c in model):
        raise ConfigurationError("GEMINI_MODEL has an invalid format.")
    return Settings(api_key=api_key, model=model)
