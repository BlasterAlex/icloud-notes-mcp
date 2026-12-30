"""Local paths and saved Apple ID for the Notes MCP."""

from __future__ import annotations

import json
import os
from pathlib import Path

APP_NAME = "icloud-notes-mcp"


def data_dir() -> Path:
    override = os.environ.get("ICLOUD_NOTES_MCP_HOME")
    if override:
        return Path(override).expanduser()
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg).expanduser() / APP_NAME
    return Path.home() / ".config" / APP_NAME


def cookie_dir() -> Path:
    return data_dir() / "cookies"


def browser_profile_dir() -> Path:
    return data_dir() / "chrome-profile"


def config_path() -> Path:
    return data_dir() / "config.json"


def ensure_data_dir() -> Path:
    path = data_dir()
    path.mkdir(parents=True, exist_ok=True)
    cookie_dir().mkdir(parents=True, exist_ok=True)
    browser_profile_dir().mkdir(parents=True, exist_ok=True)
    return path


def load_config() -> dict[str, str]:
    path = config_path()
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(raw, dict):
        return {}
    return {str(key): str(value) for key, value in raw.items() if value is not None}


def save_config(*, apple_id: str) -> None:
    ensure_data_dir()
    payload = {"apple_id": apple_id.strip()}
    config_path().write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    config_path().chmod(0o600)


def apple_id() -> str | None:
    env_id = os.environ.get("ICLOUD_APPLE_ID", "").strip()
    if env_id:
        return env_id
    stored = load_config().get("apple_id", "").strip()
    return stored or None
