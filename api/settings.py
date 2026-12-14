"""Settings and provider-test API handlers."""
from __future__ import annotations

import settings_store
from api.common import ApiError, RequestContext, optional_str, require_object
from llm.client import LLMClient, LLMError
from llm.web_search import search_web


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


def test_provider(ctx: RequestContext) -> dict:
    """Exercise a configured provider without exposing any secret value."""
    payload = require_object(ctx.body) if ctx.body else {}
    provider = optional_str(payload, "provider", "openai", 40).lower()
    if provider not in (
        "openai", "opencode", "opencode_go", "serper", "brightdata",
        "google_places", "csv",
    ):
        raise ApiError(400, "INVALID_FIELD", "Unsupported provider",
                       {"field": "provider"})
    if provider == "csv":
        return {"ok": True, "provider": provider,
                "message": "CSV import is local and needs no API connection."}
    if provider in ("openai", "opencode", "opencode_go"):
        settings = settings_store.load_settings()
        settings["llm_provider"] = provider
        client = LLMClient(settings=settings)
        if not client.available():
            label = {
                "openai": "OpenAI",
                "opencode": "OpenCode",
                "opencode_go": "OpenCode Go",
            }[provider]
            raise ApiError(
                400, "PROVIDER_NOT_CONFIGURED",
                f"Add an {label} API key before testing this provider.",
            )
        try:
            result = client.ping()
        except LLMError as exc:
            raise ApiError(exc.status, exc.code, str(exc)) from exc
        return {"ok": True, "provider": provider, **result}
    settings = settings_store.load_settings()
    response = search_web(
        "LeadForge provider health check",
        limit=1,
        providers=[provider],
        settings=settings,
    )
    errors = list(getattr(response, "errors", []) or [])
    results = list(getattr(response, "results", []) or [])
    if errors and not results:
        return {
            "ok": False,
            "provider": provider,
            "configured": False,
            "errors": errors,
            "message": errors[0].get("message") if errors else "Provider unavailable",
        }
    return {
        "ok": True,
        "provider": provider,
        "results": len(results),
        "errors": errors,
        "message": "Provider responded successfully."
        if results else "Provider is configured but returned no results.",
    }
