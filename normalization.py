"""Shared normalization helpers for LeadForge.

The functions in this module are deliberately deterministic.  They are used
for account deduplication, workspace slugs, and safe JSON fields.  None of them
perform network access or depend on the current working directory.
"""
from __future__ import annotations

import json
import re
import unicodedata
import uuid
from datetime import datetime, timezone
from urllib.parse import urlparse

LEGAL_SUFFIXES = {
    "ltd", "limited", "inc", "incorporated", "plc", "llc", "co",
    "company", "corp", "corporation", "enterprises", "enterprise", "group",
}

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_HOST_RE = re.compile(r"^[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?\.[a-z]{2,}$")


def utc_now_iso() -> str:
    """Return an ISO-8601 UTC timestamp with a trailing ``Z``."""
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def new_id() -> str:
    """Return a UUID-style identifier."""
    return str(uuid.uuid4())


def clamp(value: int | float, low: int = 0, high: int = 100) -> int:
    try:
        number = int(round(float(value)))
    except (TypeError, ValueError):
        number = 0
    return max(low, min(high, number))


def strip_text(value, max_len: int | None = None) -> str:
    text = "" if value is None else str(value).strip()
    if max_len is not None:
        text = text[:max_len]
    return text


def normalize_domain(value: str) -> str:
    """Return a bare canonical hostname or an empty string.

    ``https://www.Example.co.ke/path?q=1`` -> ``example.co.ke``
    ``example.co.ke`` -> ``example.co.ke``
    """
    raw = strip_text(value).lower()
    if not raw:
        return ""
    if "://" not in raw:
        raw = "//" + raw
    try:
        parsed = urlparse(raw)
        host = parsed.hostname or ""
    except ValueError:
        return ""
    host = host.strip(".").lower()
    if host.startswith("www."):
        host = host[4:]
    if not host or not _HOST_RE.match(host):
        return ""
    return host


def normalize_name(value: str) -> str:
    """Normalize a business name for deduplication.

    Punctuation, accents, and common legal suffixes are removed.  The function
    is intentionally conservative: it only strips suffixes at the end of the
    name, and it keeps the remaining words in order.
    """
    text = unicodedata.normalize("NFKD", strip_text(value))
    text = text.encode("ascii", "ignore").decode("ascii")
    text = text.lower().replace("&", " and ")
    text = re.sub(r"[^a-z0-9]+", " ", text).strip()
    words = [w for w in text.split() if w]
    while len(words) > 1 and words[-1] in LEGAL_SUFFIXES:
        words.pop()
    return " ".join(words)


def normalize_location(value: str) -> str:
    """Normalize a location for deduplication.

    Country names are removed so that ``Nairobi`` and ``Nairobi, Kenya`` map to
    the same value.  County and province labels are kept because they can
    distinguish genuinely different places.
    """
    text = unicodedata.normalize("NFKD", strip_text(value))
    text = text.encode("ascii", "ignore").decode("ascii")
    text = text.lower()
    text = re.sub(r"\bkenya\b", " ", text)
    text = re.sub(r"[^a-z0-9]+", " ", text).strip()
    return " ".join(text.split())


def normalize_email(value: str) -> str:
    text = strip_text(value).lower()
    return text if is_valid_email(text) else ""


def is_valid_email(value: str) -> bool:
    return bool(_EMAIL_RE.match(strip_text(value)))


def email_domain(value: str) -> str:
    text = normalize_email(value)
    return text.rsplit("@", 1)[1] if "@" in text else ""


def slugify(value: str, fallback: str = "workspace") -> str:
    text = unicodedata.normalize("NFKD", strip_text(value))
    text = text.encode("ascii", "ignore").decode("ascii").lower()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return text[:60] or fallback


def json_dumps(value, default="[]") -> str:
    try:
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    except (TypeError, ValueError):
        return default


def json_loads(value, fallback):
    if value in (None, ""):
        return fallback
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return fallback
