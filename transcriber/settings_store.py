import json
import logging
import os
import re
from pathlib import Path

from django.conf import settings
from dotenv import dotenv_values

from .prompts import DEFAULT_ANALYSIS_PROMPT

logger = logging.getLogger(__name__)

SETTINGS_FIELDS = ("model", "custom_prompt", "api_key", "completion_sound")


def empty_settings() -> dict:
    return {
        "model": "",
        "custom_prompt": "",
        "api_key": "",
        "completion_sound": False,
    }


def load_local_settings() -> dict:
    values = empty_settings()
    path = Path(settings.SCENESCRIBE_LOCAL_SETTINGS_FILE)
    if not path.exists():
        return values
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        logger.warning("Could not read local settings file; using defaults.")
        return values
    if not isinstance(loaded, dict):
        return values
    for field in SETTINGS_FIELDS:
        if field in loaded and isinstance(loaded[field], type(values[field])):
            values[field] = loaded[field]
    return values


def save_local_settings(values: dict) -> None:
    path = Path(settings.SCENESCRIBE_LOCAL_SETTINGS_FILE)
    path.parent.mkdir(parents=True, exist_ok=True)
    cleaned = empty_settings()
    for field in SETTINGS_FIELDS:
        if field in values and isinstance(values[field], type(cleaned[field])):
            cleaned[field] = values[field]
    temporary_path = path.with_name(path.name + ".tmp")
    temporary_path.write_text(json.dumps(cleaned, indent=2), encoding="utf-8")
    if os.name == "posix":
        os.chmod(temporary_path, 0o600)
    os.replace(temporary_path, path)


KEY_SEPARATORS = re.compile(r"[,;\u060c\s]+")
EXAMPLE_KEY = "your-gemini-api-key-here"


def parse_api_keys(raw: str) -> list[str]:
    """Split a comma-separated key list, dropping blanks and duplicates."""
    keys = (part.strip("\"'") for part in KEY_SEPARATORS.split(raw or ""))
    return list(dict.fromkeys(key for key in keys if key and key != EXAMPLE_KEY))


def get_env_api_keys() -> list[str]:
    # Read the file on each call so edits to .env apply without a restart.
    raw = None
    try:
        raw = dotenv_values(settings.SCENESCRIBE_ENV_FILE, encoding="utf-8-sig").get(
            "GEMINI_API_KEY"
        )
    except (OSError, ValueError):
        logger.warning("Could not read the .env file.")
    if raw is None:
        raw = os.environ.get("GEMINI_API_KEY", "")
    return parse_api_keys(raw)


def get_api_keys() -> list[str]:
    return parse_api_keys(load_local_settings()["api_key"]) or get_env_api_keys()


def keys_come_from_env() -> bool:
    return not parse_api_keys(load_local_settings()["api_key"]) and bool(get_env_api_keys())


def get_model_name() -> str:
    return load_local_settings()["model"].strip() or settings.SCENESCRIBE_DEFAULT_MODEL


def get_custom_prompt() -> str:
    return load_local_settings()["custom_prompt"].strip() or DEFAULT_ANALYSIS_PROMPT


def get_completion_sound_enabled() -> bool:
    return bool(load_local_settings()["completion_sound"])
