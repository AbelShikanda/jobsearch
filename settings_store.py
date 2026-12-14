"""Global LeadForge settings and secrets.

Non-secret settings live in ``profile/settings.json``.  Secrets live only in
``.env`` and are never written to the settings file.  The public view of a
secret is always masked.
"""
from __future__ import annotations

import json
import logging
import os
import re
import tempfile
from copy import deepcopy
from pathlib import Path
from urllib.parse import urlparse

import config

log = logging.getLogger("leadforge.settings")

BASE_DIR = Path(__file__).resolve().parent

SECRET_ENV = {
    "openai_api_key": "OPENAI_API_KEY",
    "opencode_api_key": "OPENCODE_API_KEY",
    "serper_api_key": "SERPER_API_KEY",
    "brightdata_api_key": "BRIGHTDATA_API_KEY",
    "brightdata_zone": "BRIGHTDATA_ZONE",
    "google_places_api_key": "GOOGLE_PLACES_API_KEY",
    "hunter_api_key": "HUNTER_API_KEY",
    "anthropic_api_key": "ANTHROPIC_API_KEY",
}
SECRET_KEYS = tuple(SECRET_ENV)

DEFAULTS = {
    "llm_provider": "openai",
    "openai_base_url": "https://api.openai.com/v1",
    "opencode_base_url": "https://opencode.ai/inference/openai/v1",
    "opencode_go_base_url": "https://opencode.ai/inference/go/openai/v1",
    "discovery_model": "gpt-4o",
    "pitch_model": "gpt-4o-mini",
    "enrichment_model": "gpt-4o-mini",
    "llm_timeout_seconds": 120,
    "llm_max_retries": 2,
    "llm_temperature": 0.3,
    "llm_max_tokens": 8000,
    "llm_requests_per_minute": 0,
    "discovery_provider": "openai",
    "fallback_chain": ["serper", "brightdata", "google_places", "csv"],
    "enrichment_concurrency": 4,
    "enable_website_enrichment": True,
    "enable_contact_finder": True,
    "enable_signal_collector": True,
    "smtp_mx_check": True,
    "hunter_enabled": False,
    "qualification_threshold": 45,
    "fit_weight": 0.6,
    "intent_weight": 0.4,
    "signal_weight_hiring": 30,
    "signal_weight_expansion": 20,
    "signal_weight_technology": 25,
    "signal_weight_news": 15,
    "signal_freshness_days": 90,
    "sender_name": "",
    "sender_email": "",
    "email_signature": "",
    "default_outreach_tone": "concise",
    "draft_only": True,
    "suppression_check": True,
    "theme": "midnight",
    "date_range": "30d",
    "date_format": "locale_short",
    "currency": "KES",
    "timezone": "Africa/Nairobi",
    "default_workspace_id": "",
    "data_retention_days": 365,
    "daily_send_limit": 50,
    "notify_campaign_complete": True,
    "notify_research_failure": True,
    "notify_new_qualified": True,
    "notify_follow_up": True,
}

THEMES = ("midnight", "ivory", "signal")
DATE_RANGES = ("7d", "30d", "90d", "12m", "custom")

ALLOWED_PROVIDERS = ("openai", "serper", "brightdata", "google_places", "csv")

PROVIDER_LABELS = {
    "openai": "OpenAI",
    "opencode": "OpenCode (pay-as-you-go)",
    "opencode_go": "OpenCode Go (subscription)",
    "serper": "Serper",
    "brightdata": "Bright Data",
    "google_places": "Google Places",
    "hunter": "Hunter.io",
    "anthropic": "Anthropic (legacy)",
}


class SettingsError(ValueError):
    def __init__(self, message: str, details: dict | None = None):
        super().__init__(message)
        self.details = details or {}


def _base_path(path: str | Path | None, default: Path) -> Path:
    target = Path(path) if path else default
    if not target.is_absolute():
        target = BASE_DIR / target
    return target


def settings_path(path: str | Path | None = None) -> Path:
    return _base_path(path, config.SETTINGS_PATH)


def env_path(path: str | Path | None = None) -> Path:
    return _base_path(path, config.ENV_PATH)


def _defaults() -> dict:
    return deepcopy(DEFAULTS)


def _as_bool(value, key: str) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        text = value.strip().lower()
        if text in ("true", "1", "yes", "on"):
            return True
        if text in ("false", "0", "no", "off", ""):
            return False
    raise SettingsError(f"{key} must be a boolean", {"field": key})


def _as_int(value, key: str, low: int, high: int) -> int:
    if isinstance(value, bool):
        raise SettingsError(f"{key} must be an integer", {"field": key})
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise SettingsError(f"{key} must be an integer", {"field": key}) from None
    if number < low or number > high:
        raise SettingsError(
            f"{key} must be between {low} and {high}",
            {"field": key, "min": low, "max": high},
        )
    return number


def _as_float(value, key: str, low: float, high: float) -> float:
    if isinstance(value, bool):
        raise SettingsError(f"{key} must be a number", {"field": key})
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise SettingsError(f"{key} must be a number", {"field": key}) from None
    if number < low or number > high:
        raise SettingsError(
            f"{key} must be between {low} and {high}",
            {"field": key, "min": low, "max": high},
        )
    return number


def _as_text(value, key: str, max_len: int = 200, allow_empty: bool = True) -> str:
    text = "" if value is None else str(value).strip()
    if not allow_empty and not text:
        raise SettingsError(f"{key} is required", {"field": key})
    if len(text) > max_len:
        raise SettingsError(
            f"{key} must be at most {max_len} characters",
            {"field": key, "max_length": max_len},
        )
    if "\x00" in text:
        raise SettingsError(f"{key} contains an invalid character", {"field": key})
    return text


def _as_list(value, key: str) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        items = re.split(r"[\n,]+", value)
    elif isinstance(value, (list, tuple)):
        items = list(value)
    else:
        raise SettingsError(f"{key} must be a list", {"field": key})
    result: list[str] = []
    for item in items:
        text = str(item).strip()
        if text and text not in result:
            result.append(text)
    return result


def _validate_url(value: str, key: str) -> str:
    text = _as_text(value, key, max_len=300, allow_empty=False).rstrip("/")
    parsed = urlparse(text)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise SettingsError(
            f"{key} must be a valid http(s) URL", {"field": key}
        )
    if parsed.scheme == "http" and parsed.hostname not in ("127.0.0.1", "localhost"):
        raise SettingsError(
            f"{key} must use https unless it points to localhost",
            {"field": key},
        )
    return text


def _validate_email(value: str, key: str) -> str:
    text = _as_text(value, key, max_len=254)
    if not text:
        return ""
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", text):
        raise SettingsError(f"{key} must be a valid email address", {"field": key})
    return text


def coerce_settings(values: dict, *, strict: bool = False) -> dict:
    if not isinstance(values, dict):
        raise SettingsError("settings must be an object")
    unknown = sorted(set(values) - set(DEFAULTS))
    if unknown and strict:
        raise SettingsError(
            "Unknown setting field(s): " + ", ".join(unknown),
            {"fields": unknown},
        )

    out = _defaults()
    for key in DEFAULTS:
        if key not in values:
            continue
        value = values[key]
        if key == "llm_provider":
            out[key] = _as_text(value, key, max_len=40, allow_empty=False).lower()
            if out[key] not in ("openai", "opencode", "opencode_go"):
                raise SettingsError(
                    "llm_provider must be 'openai', 'opencode', or 'opencode_go'",
                    {"field": key},
                )
        elif key in ("openai_base_url", "opencode_base_url",
                     "opencode_go_base_url"):
            out[key] = _validate_url(value, key)
        elif key in ("discovery_model", "pitch_model", "enrichment_model"):
            out[key] = _as_text(value, key, max_len=100, allow_empty=False)
        elif key in ("llm_timeout_seconds", "llm_max_retries", "enrichment_concurrency",
                     "llm_max_tokens", "llm_requests_per_minute",
                     "qualification_threshold", "signal_weight_hiring",
                     "signal_weight_expansion", "signal_weight_technology",
                     "signal_weight_news", "signal_freshness_days"):
            limits = {
                "llm_timeout_seconds": (1, 300),
                "llm_max_retries": (0, 5),
                "llm_max_tokens": (256, 32000),
                "llm_requests_per_minute": (0, 600),
                "enrichment_concurrency": (1, 16),
                "qualification_threshold": (0, 100),
                "signal_weight_hiring": (0, 100),
                "signal_weight_expansion": (0, 100),
                "signal_weight_technology": (0, 100),
                "signal_weight_news": (0, 100),
                "signal_freshness_days": (1, 3650),
            }[key]
            out[key] = _as_int(value, key, *limits)
        elif key in ("fit_weight", "intent_weight", "llm_temperature"):
            out[key] = _as_float(value, key, 0.0, 1.0)
        elif key == "discovery_provider":
            out[key] = _as_text(value, key, max_len=40, allow_empty=False).lower()
            if out[key] not in ALLOWED_PROVIDERS:
                raise SettingsError(
                    "discovery_provider is not supported", {"field": key}
                )
        elif key == "fallback_chain":
            chain = [x.lower() for x in _as_list(value, key)]
            bad = [x for x in chain if x not in ALLOWED_PROVIDERS]
            if bad:
                raise SettingsError(
                    "Unknown fallback provider(s): " + ", ".join(bad),
                    {"field": key, "providers": bad},
                )
            out[key] = list(dict.fromkeys(chain))
        elif key in ("sender_name",):
            out[key] = _as_text(value, key, max_len=120)
        elif key in ("sender_email",):
            out[key] = _validate_email(value, key)
        elif key == "email_signature":
            out[key] = _as_text(value, key, max_len=2000)
        elif key == "theme":
            out[key] = _as_text(value, key, max_len=20, allow_empty=False).lower()
            if out[key] not in THEMES:
                raise SettingsError(
                    "theme must be one of: " + ", ".join(THEMES), {"field": key}
                )
        elif key == "date_range":
            out[key] = _as_text(value, key, max_len=20, allow_empty=False).lower()
            if out[key] not in DATE_RANGES:
                raise SettingsError(
                    "date_range must be one of: " + ", ".join(DATE_RANGES),
                    {"field": key},
                )
        elif key == "date_format":
            out[key] = _as_text(value, key, max_len=30, allow_empty=False)
            if out[key] not in ("iso", "locale_short", "locale_long", "relative"):
                raise SettingsError(
                    "date_format must be iso, locale_short, locale_long, or relative",
                    {"field": key},
                )
        elif key == "default_outreach_tone":
            out[key] = _as_text(value, key, max_len=40, allow_empty=False)
        elif key in ("currency", "timezone", "default_workspace_id"):
            out[key] = _as_text(value, key, max_len=100)
        elif key in ("data_retention_days", "daily_send_limit"):
            low, high = (1, 3650) if key == "data_retention_days" else (1, 1000)
            out[key] = _as_int(value, key, low, high)
        elif isinstance(DEFAULTS[key], bool):
            out[key] = _as_bool(value, key)
        elif isinstance(DEFAULTS[key], int):
            out[key] = _as_int(value, key, -10**9, 10**9)
        elif isinstance(DEFAULTS[key], float):
            out[key] = _as_float(value, key, -10**9, 10**9)
        elif isinstance(DEFAULTS[key], list):
            out[key] = _as_list(value, key)
        else:
            out[key] = _as_text(value, key)

    # Cross-field validation.
    if abs((out["fit_weight"] + out["intent_weight"]) - 1.0) > 0.011:
        raise SettingsError(
            "fit_weight and intent_weight must add up to 1.0",
            {"fields": ["fit_weight", "intent_weight"]},
        )
    return out


def load_settings(path: str | Path | None = None) -> dict:
    target = settings_path(path)
    if not target.exists():
        return _defaults()
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (ValueError, OSError) as exc:
        log.warning("Could not read settings file %s: %s", target, exc)
        return _defaults()
    if not isinstance(raw, dict):
        return _defaults()
    # Secrets must never live in the settings file.
    filtered = {k: v for k, v in raw.items() if k in DEFAULTS}
    try:
        return coerce_settings(filtered)
    except SettingsError as exc:
        log.warning("Invalid settings file %s: %s", target, exc)
        return _defaults()


def _format_env_value(value: str) -> str:
    if re.fullmatch(r"[A-Za-z0-9_\-\.:/@+]+", value):
        return value
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _atomic_write(path: Path, text: str, mode: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=".lf-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(tmp_name, path)
        if mode is not None and os.name != "nt":
            try:
                os.chmod(path, mode)
            except OSError:
                pass
    finally:
        if os.path.exists(tmp_name):
            try:
                os.unlink(tmp_name)
            except OSError:
                pass


def write_env_values(values: dict[str, str], clear: list[str] | None = None,
                     path: str | Path | None = None) -> None:
    """Write secret values into .env while preserving comments and other keys.

    ``values`` and ``clear`` use environment variable names, not logical keys.
    """
    target = env_path(path)
    lines = []
    if target.exists():
        try:
            lines = target.read_text(encoding="utf-8").splitlines()
        except OSError as exc:
            raise SettingsError(f"Could not read .env: {exc}") from exc

    set_values = {k: str(v).strip() for k, v in values.items() if str(v).strip()}
    clear_keys = set(clear or [])
    pattern = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=")

    output: list[str] = []
    seen: set[str] = set()
    for line in lines:
        match = pattern.match(line)
        if not match:
            output.append(line)
            continue
        key = match.group(1)
        if key in set_values:
            if key not in seen:
                output.append(f"{key}={_format_env_value(set_values[key])}")
                seen.add(key)
            continue
        if key in clear_keys:
            seen.add(key)
            continue
        output.append(line)

    for key, value in set_values.items():
        if key not in seen:
            output.append(f"{key}={_format_env_value(value)}")

    text = "\n".join(output).rstrip("\n") + "\n"
    _atomic_write(target, text, mode=0o600)

    for key, value in set_values.items():
        os.environ[key] = value
    for key in clear_keys:
        # A supplied value wins if a caller accidentally sends the same key in
        # both lists; the .env file already reflects that precedence above.
        if key not in set_values:
            os.environ.pop(key, None)


def mask_secret(value: str) -> str:
    if not value:
        return ""
    if len(value) <= 8:
        return "••••"
    return f"{value[:3]}…{value[-4:]}"


def _secret_public(env_name: str) -> dict:
    value = os.getenv(env_name, "")
    return {
        "configured": bool(value),
        "preview": mask_secret(value),
        "env": env_name,
    }


def provider_statuses() -> dict:
    openai = _secret_public("OPENAI_API_KEY")
    opencode = _secret_public("OPENCODE_API_KEY")
    serper = _secret_public("SERPER_API_KEY")
    brightdata_key = _secret_public("BRIGHTDATA_API_KEY")
    brightdata_zone = _secret_public("BRIGHTDATA_ZONE")
    google = _secret_public("GOOGLE_PLACES_API_KEY")
    hunter = _secret_public("HUNTER_API_KEY")
    return {
        "openai": {
            "label": PROVIDER_LABELS["openai"],
            "configured": openai["configured"],
            "source": "env" if openai["configured"] else None,
        },
        "opencode": {
            "label": PROVIDER_LABELS["opencode"],
            "configured": opencode["configured"],
            "source": "env" if opencode["configured"] else None,
        },
        "opencode_go": {
            "label": PROVIDER_LABELS["opencode_go"],
            "configured": opencode["configured"],
            "source": "env" if opencode["configured"] else None,
        },
        "serper": {
            "label": PROVIDER_LABELS["serper"],
            "configured": serper["configured"],
            "source": "env" if serper["configured"] else None,
        },
        "brightdata": {
            "label": PROVIDER_LABELS["brightdata"],
            "configured": brightdata_key["configured"] and brightdata_zone["configured"],
            "source": "env" if brightdata_key["configured"] else None,
        },
        "google_places": {
            "label": PROVIDER_LABELS["google_places"],
            "configured": google["configured"],
            "source": "env" if google["configured"] else None,
        },
        "hunter": {
            "label": PROVIDER_LABELS["hunter"],
            "configured": hunter["configured"],
            "source": "env" if hunter["configured"] else None,
        },
    }


def public_settings(path: str | Path | None = None,
                    env_path_override: str | Path | None = None) -> dict:
    settings = load_settings(path)
    return {
        "settings": settings,
        "secrets": {key: _secret_public(env) for key, env in SECRET_ENV.items()},
        "providers": provider_statuses(),
        "defaults": _defaults(),
        "meta": {
            "settings_path": str(settings_path(path)),
            "env_path": str(env_path(env_path_override)),
            "provider": settings.get("llm_provider", "openai"),
            "version": config.APP_VERSION,
        },
    }


def save_payload(payload: dict, path: str | Path | None = None,
                 env_path_override: str | Path | None = None) -> dict:
    if not isinstance(payload, dict):
        raise SettingsError("Request body must be an object")

    allowed = {"settings", "secrets", "clear_secrets", "reset"}
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise SettingsError(
            "Unknown request field(s): " + ", ".join(unknown),
            {"fields": unknown},
        )

    if payload.get("reset"):
        settings = _defaults()
    else:
        provided = payload.get("settings") or {}
        if not isinstance(provided, dict):
            raise SettingsError("settings must be an object")
        settings = coerce_settings({**load_settings(path), **provided}, strict=True)

    secrets = payload.get("secrets") or {}
    if not isinstance(secrets, dict):
        raise SettingsError("secrets must be an object")
    unknown_secrets = sorted(set(secrets) - set(SECRET_ENV))
    if unknown_secrets:
        raise SettingsError(
            "Unknown secret field(s): " + ", ".join(unknown_secrets),
            {"fields": unknown_secrets},
        )

    clear = payload.get("clear_secrets") or []
    if not isinstance(clear, list):
        raise SettingsError("clear_secrets must be a list")
    clear = [str(x) for x in clear]
    unknown_clear = sorted(set(clear) - set(SECRET_ENV))
    if unknown_clear:
        raise SettingsError(
            "Unknown secret field(s): " + ", ".join(unknown_clear),
            {"fields": unknown_clear},
        )

    env_values: dict[str, str] = {}
    for key, value in secrets.items():
        text = "" if value is None else str(value).strip()
        if not text:
            continue
        if len(text) > 1000 or "\x00" in text or "\n" in text or "\r" in text:
            raise SettingsError(
                f"{key} is not a valid secret value", {"field": key}
            )
        env_values[SECRET_ENV[key]] = text

    target_settings = settings_path(path)
    _atomic_write(
        target_settings,
        json.dumps(settings, indent=2, ensure_ascii=False) + "\n",
        mode=0o600,
    )
    write_env_values(
        env_values,
        [SECRET_ENV[key] for key in clear],
        path=env_path(env_path_override),
    )
    apply_to_config(settings)
    return public_settings(path, env_path_override)


def reset_settings(path: str | Path | None = None,
                   env_path_override: str | Path | None = None) -> dict:
    return save_payload({"reset": True}, path, env_path_override)


def apply_to_config(settings: dict | None = None) -> dict:
    settings = settings or load_settings()
    config.OPENAI_API_KEY = os.getenv("OPENAI_API_KEY") or None
    config.OPENCODE_API_KEY = os.getenv("OPENCODE_API_KEY") or None
    config.OPENAI_BASE_URL = settings["openai_base_url"]
    config.OPENCODE_BASE_URL = settings["opencode_base_url"]
    config.OPENCODE_GO_BASE_URL = settings["opencode_go_base_url"]
    config.LLM_PROVIDER = settings["llm_provider"]
    config.OPENAI_DISCOVERY_MODEL = settings["discovery_model"]
    config.OPENAI_PITCH_MODEL = settings["pitch_model"]
    config.OPENAI_ENRICHMENT_MODEL = settings["enrichment_model"]
    config.LLM_TIMEOUT_SECONDS = settings["llm_timeout_seconds"]
    config.LLM_MAX_RETRIES = settings["llm_max_retries"]
    config.LLM_TEMPERATURE = settings["llm_temperature"]
    config.LLM_MAX_TOKENS = settings["llm_max_tokens"]
    config.LLM_REQUESTS_PER_MINUTE = settings["llm_requests_per_minute"]
    config.ENRICHMENT_CONCURRENCY = settings["enrichment_concurrency"]
    config.LEADFORGE_QUALIFY_THRESHOLD = settings["qualification_threshold"]
    config.FIT_WEIGHT = settings["fit_weight"]
    config.INTENT_WEIGHT = settings["intent_weight"]
    config.SIGNAL_WEIGHTS = {
        "hiring": settings["signal_weight_hiring"],
        "expansion": settings["signal_weight_expansion"],
        "technology": settings["signal_weight_technology"],
        "news": settings["signal_weight_news"],
    }
    config.SIGNAL_FRESHNESS_DAYS = settings["signal_freshness_days"]
    config.SERPER_API_KEY = os.getenv("SERPER_API_KEY") or None
    config.BRIGHTDATA_API_KEY = os.getenv("BRIGHTDATA_API_KEY") or None
    config.BRIGHTDATA_ZONE = os.getenv("BRIGHTDATA_ZONE") or None
    config.GOOGLE_PLACES_API_KEY = os.getenv("GOOGLE_PLACES_API_KEY") or None
    config.HUNTER_API_KEY = os.getenv("HUNTER_API_KEY") or None
    config.ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY") or None
    return settings
