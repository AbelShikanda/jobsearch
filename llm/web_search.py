"""Provider-ordered public web search for discovery and enrichment.

Every result is attributed to the provider that returned it.  If no provider
is configured or all providers fail, the function returns an empty result with
structured errors rather than inventing data.
"""
from __future__ import annotations

import json
import os
import urllib.parse
from dataclasses import dataclass, field
from typing import Iterable

import requests

import normalization
import settings_store


@dataclass
class SearchResult:
    title: str
    url: str
    snippet: str
    source: str
    retrieved_at: str = field(default_factory=normalization.utc_now_iso)

    def to_dict(self) -> dict:
        return {
            "title": self.title,
            "url": self.url,
            "snippet": self.snippet,
            "source": self.source,
            "retrieved_at": self.retrieved_at,
        }


@dataclass
class SearchResponse:
    results: list[SearchResult]
    errors: list[dict]
    providers_tried: list[str]

    def to_dict(self) -> dict:
        return {
            "results": [r.to_dict() for r in self.results],
            "errors": self.errors,
            "providers_tried": self.providers_tried,
        }


class ProviderUnavailable(RuntimeError):
    pass


def _clean(value) -> str:
    return normalization.strip_text(value, 1000)


def _result(title, url, snippet, source) -> SearchResult | None:
    title = _clean(title)
    url = _clean(url)
    if not title or not url.lower().startswith(("http://", "https://")):
        return None
    return SearchResult(
        title=title[:200],
        url=url[:1000],
        snippet=_clean(snippet)[:1000],
        source=source,
    )


def _dedupe(results: Iterable[SearchResult], limit: int) -> list[SearchResult]:
    seen: set[str] = set()
    output: list[SearchResult] = []
    for item in results:
        key = item.url.rstrip("/").lower()
        if key in seen:
            continue
        seen.add(key)
        output.append(item)
        if len(output) >= limit:
            break
    return output


def _search_serper(query, limit, settings, session) -> list[SearchResult]:
    key = os.getenv("SERPER_API_KEY")
    if not key:
        raise ProviderUnavailable("SERPER_API_KEY is not configured")
    response = session.post(
        "https://google.serper.dev/search",
        headers={"X-API-KEY": key, "Content-Type": "application/json"},
        json={"q": query, "num": max(1, min(limit, 20)), "gl": "ke", "hl": "en"},
        timeout=(5, int(settings["llm_timeout_seconds"])),
    )
    if response.status_code in (401, 403):
        raise ProviderUnavailable("Serper rejected the API key")
    if response.status_code == 429:
        raise ProviderUnavailable("Serper rate limit reached")
    if not response.ok:
        raise ProviderUnavailable(f"Serper returned HTTP {response.status_code}")
    data = response.json()
    if not isinstance(data, dict):
        raise ProviderUnavailable("Serper returned an invalid response")
    results = []
    for item in data.get("organic", []) or []:
        if not isinstance(item, dict):
            continue
        parsed = _result(
            item.get("title"), item.get("link"), item.get("snippet"), "serper"
        )
        if parsed:
            results.append(parsed)
    return results


def _search_brightdata(query, limit, settings, session) -> list[SearchResult]:
    key = os.getenv("BRIGHTDATA_API_KEY")
    zone = os.getenv("BRIGHTDATA_ZONE")
    if not key or not zone:
        raise ProviderUnavailable("Bright Data key/zone is not configured")
    search_url = (
        "https://www.google.com/search?q="
        f"{urllib.parse.quote_plus(query)}&gl=ke&hl=en"
    )
    response = session.post(
        "https://api.brightdata.com/request",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        json={"zone": zone, "url": search_url, "format": "json", "data_format": "parsed"},
        timeout=(5, max(30, int(settings["llm_timeout_seconds"]))),
    )
    if response.status_code in (401, 403):
        raise ProviderUnavailable("Bright Data rejected the API key")
    if not response.ok:
        raise ProviderUnavailable(f"Bright Data returned HTTP {response.status_code}")
    wrapper = response.json()
    if not isinstance(wrapper, dict):
        raise ProviderUnavailable("Bright Data returned an invalid wrapper")
    if wrapper.get("status_code", 200) != 200 or not wrapper.get("body"):
        raise ProviderUnavailable("Bright Data returned an empty search body")
    body = wrapper["body"]
    if isinstance(body, dict):
        data = body
    else:
        try:
            data = json.loads(body)
        except (TypeError, ValueError):
            raise ProviderUnavailable("Bright Data returned invalid JSON") from None
    if not isinstance(data, dict):
        raise ProviderUnavailable("Bright Data returned an invalid search body")
    results = []
    for item in (data.get("organic") or data.get("results") or []):
        if not isinstance(item, dict):
            continue
        parsed = _result(
            item.get("title") or item.get("source"),
            item.get("link"),
            item.get("description") or item.get("snippet"),
            "brightdata",
        )
        if parsed:
            results.append(parsed)
    return results


def _search_google_places(query, limit, settings, session) -> list[SearchResult]:
    key = os.getenv("GOOGLE_PLACES_API_KEY")
    if not key:
        raise ProviderUnavailable("GOOGLE_PLACES_API_KEY is not configured")
    response = session.post(
        "https://places.googleapis.com/v1/places:searchText",
        headers={
            "X-Goog-Api-Key": key,
            "Content-Type": "application/json",
            "X-Goog-FieldMask": (
                "places.id,places.displayName,places.formattedAddress,"
                "places.websiteUri,places.googleMapsUri"
            ),
        },
        json={"textQuery": query, "maxResultCount": max(1, min(limit, 20))},
        timeout=(5, int(settings["llm_timeout_seconds"])),
    )
    if response.status_code in (401, 403):
        raise ProviderUnavailable("Google Places rejected the API key")
    if not response.ok:
        raise ProviderUnavailable(f"Google Places returned HTTP {response.status_code}")
    data = response.json()
    if not isinstance(data, dict):
        raise ProviderUnavailable("Google Places returned an invalid response")
    results = []
    for place in data.get("places", []) or []:
        if not isinstance(place, dict):
            continue
        display = place.get("displayName")
        name = ((display or {}).get("text") or "").strip() if isinstance(display, dict) else ""
        url = place.get("websiteUri") or place.get("googleMapsUri") or ""
        parsed = _result(
            name,
            url,
            place.get("formattedAddress") or "",
            "google_places",
        )
        if parsed:
            results.append(parsed)
    return results


def _search_openai(query, limit, settings, session) -> list[SearchResult]:
    key = os.getenv("OPENAI_API_KEY")
    if not key:
        raise ProviderUnavailable("OPENAI_API_KEY is not configured")
    base = (settings.get("openai_base_url") or "https://api.openai.com/v1").rstrip("/")
    response = session.post(
        f"{base}/responses",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        json={
            "model": settings["discovery_model"],
            "tools": [{"type": "web_search_preview"}],
            "input": query,
        },
        timeout=(5, int(settings["llm_timeout_seconds"])),
    )
    if not response.ok:
        raise ProviderUnavailable(f"OpenAI web search returned HTTP {response.status_code}")
    data = response.json()
    if not isinstance(data, dict):
        raise ProviderUnavailable("OpenAI web search returned an invalid response")
    results = []
    for item in data.get("output", []) or []:
        if not isinstance(item, dict) or item.get("type") != "message":
            continue
        for content in item.get("content", []) or []:
            if not isinstance(content, dict) or content.get("type") != "output_text":
                continue
            for annotation in content.get("annotations", []) or []:
                if not isinstance(annotation, dict):
                    continue
                if annotation.get("type") != "url_citation":
                    continue
                parsed = _result(
                    annotation.get("title") or "OpenAI web result",
                    annotation.get("url"),
                    content.get("text") or "",
                    "openai",
                )
                if parsed:
                    results.append(parsed)
    return results


PROVIDERS = {
    "serper": _search_serper,
    "brightdata": _search_brightdata,
    "google_places": _search_google_places,
    "openai": _search_openai,
}


def search_web(
    query: str,
    *,
    limit: int = 8,
    providers: list[str] | None = None,
    settings: dict | None = None,
    session: requests.Session | None = None,
) -> SearchResponse:
    text = normalization.strip_text(query)
    if not text:
        return SearchResponse([], [{"provider": "", "code": "EMPTY_QUERY",
                                    "message": "Search query is empty"}], [])
    settings = settings or settings_store.load_settings()
    order = [p.lower() for p in (providers or ["serper", "brightdata", "google_places"])]
    order = [p for p in order if p in PROVIDERS]
    session = session or requests.Session()

    errors: list[dict] = []
    tried: list[str] = []
    for provider in order:
        tried.append(provider)
        try:
            results = PROVIDERS[provider](text, max(1, int(limit)), settings, session)
        except ProviderUnavailable as exc:
            errors.append({
                "provider": provider,
                "code": "PROVIDER_UNAVAILABLE",
                "message": normalization.strip_text(exc, 300),
            })
            continue
        except requests.exceptions.RequestException as exc:
            errors.append({
                "provider": provider,
                "code": "PROVIDER_REQUEST_FAILED",
                "message": normalization.strip_text(exc, 300),
            })
            continue
        except (ValueError, TypeError) as exc:
            errors.append({
                "provider": provider,
                "code": "PROVIDER_BAD_RESPONSE",
                "message": normalization.strip_text(exc, 300),
            })
            continue
        deduped = _dedupe(results, max(1, int(limit)))
        if deduped:
            return SearchResponse(deduped, errors, tried)

    return SearchResponse([], errors, tried)
