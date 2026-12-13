"""Settings and LLM-test API handlers."""
from __future__ import annotations

import settings_store
from api.common import ApiError, RequestContext, optional_str, require_object
from llm.client import LLMClient, LLMError


def get_global(ctx: RequestContext) -> dict:
    return {"ok": True, **settings_store.public_settings()}


def post_global(ctx: RequestContext) -> dict:
    payload = require_object(ctx.body)
    try:
        result = settings_store.save_payload(payload)
    except settings_store.SettingsError as exc:
        raise ApiError(400, "INVALID_SETTINGS", str(exc), exc.details) from exc
    return {"ok": True, **result}


def test_llm(ctx: RequestContext) -> dict:
    payload = require_object(ctx.body) if ctx.body else {}
    model = optional_str(payload, "model", "", 100)
    client = LLMClient()
    if not client.available():
        raise ApiError(
            400,
            "LLM_NOT_CONFIGURED",
            "Add an OpenAI API key in Settings before testing the connection.",
        )
    try:
        result = client.ping(model or None)
    except LLMError as exc:
        raise ApiError(exc.status, exc.code, str(exc)) from exc
    return {"ok": True, **result}
