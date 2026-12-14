"""OpenAI-compatible LLM client with bounded retries and structured output."""
from __future__ import annotations

import json
import logging
import os
import random
import re
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

import requests

import config
import normalization
import settings_store

log = logging.getLogger("leadforge.llm")
_usage_lock = threading.Lock()
_request_lock = threading.Lock()
_request_times: list[float] = []


class LLMError(Exception):
    code = "LLM_ERROR"
    status = 502


class LLMUnavailable(LLMError):
    code = "LLM_NOT_CONFIGURED"
    status = 400


class LLMAuthError(LLMError):
    code = "LLM_AUTH_FAILED"
    status = 502


class LLMRateLimitError(LLMError):
    code = "LLM_RATE_LIMITED"
    status = 429


class LLMTimeoutError(LLMError):
    code = "LLM_TIMEOUT"
    status = 504


class LLMResponseError(LLMError):
    code = "LLM_BAD_RESPONSE"
    status = 502


class LLMTokenLimitError(LLMResponseError):
    code = "LLM_TOKEN_LIMIT"


@dataclass
class LLMResult:
    text: str
    model: str
    provider: str = "openai"
    latency_ms: int = 0
    attempts: int = 1
    usage: dict = field(default_factory=dict)
    data: dict | None = None


def _sanitize(message: str) -> str:
    text = str(message or "").replace("\n", " ").strip()
    text = re.sub(r"sk-[A-Za-z0-9_\-]{8,}", "sk-***", text)
    return text[:300]


def _extract_json(text: str) -> Any:
    raw = (text or "").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```[A-Za-z0-9_-]*\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw).strip()
    candidates = []
    for opener, closer in (("{", "}"), ("[", "]")):
        start = raw.find(opener)
        end = raw.rfind(closer)
        if start != -1 and end > start:
            candidates.append(raw[start:end + 1])
    for candidate in candidates:
        try:
            return json.loads(candidate)
        except ValueError:
            continue
    raise LLMResponseError("The model did not return valid JSON")


def _type_matches(value: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "null":
        return value is None
    return True


def validate_structured(value: Any, schema: dict, path: str = "$") -> None:
    """Validate the subset of JSON Schema used by LeadForge prompts."""
    if not isinstance(schema, dict):
        return
    expected = schema.get("type")
    if expected:
        types = expected if isinstance(expected, list) else [expected]
        if not any(_type_matches(value, item) for item in types):
            raise LLMResponseError(
                f"Structured output type mismatch at {path}: expected {expected}"
            )
    if "enum" in schema and value not in schema["enum"]:
        raise LLMResponseError(f"Structured output value not allowed at {path}")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            raise LLMResponseError(f"Structured output below minimum at {path}")
        if "maximum" in schema and value > schema["maximum"]:
            raise LLMResponseError(f"Structured output above maximum at {path}")
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                raise LLMResponseError(f"Structured output missing '{key}' at {path}")
        properties = schema.get("properties", {})
        for key, item in value.items():
            if key in properties:
                validate_structured(item, properties[key], f"{path}.{key}")
            elif schema.get("additionalProperties") is False:
                raise LLMResponseError(
                    f"Structured output has unexpected field '{key}' at {path}"
                )
    if isinstance(value, list) and isinstance(schema.get("items"), dict):
        for index, item in enumerate(value):
            validate_structured(item, schema["items"], f"{path}[{index}]")


class LLMClient:
    def __init__(
        self,
        settings: dict | None = None,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        session: requests.Session | None = None,
    ):
        self.settings = (
            settings_store.coerce_settings(settings)
            if settings is not None
            else settings_store.load_settings()
        )
        self.provider = (self.settings.get("llm_provider") or "openai").lower()
        if self.provider in ("opencode", "opencode_go"):
            env_key = os.getenv("OPENCODE_API_KEY") or getattr(
                config, "OPENCODE_API_KEY", None
            )
            if self.provider == "opencode_go":
                default_base_url = self.settings.get(
                    "opencode_go_base_url",
                    "https://opencode.ai/inference/go/openai/v1",
                )
            else:
                default_base_url = self.settings.get(
                    "opencode_base_url", "https://opencode.ai/inference/openai/v1"
                )
        else:
            env_key = os.getenv("OPENAI_API_KEY") or getattr(
                config, "OPENAI_API_KEY", None
            )
            default_base_url = self.settings["openai_base_url"]
        self.api_key = api_key if api_key is not None else env_key
        self.base_url = (base_url or default_base_url).rstrip("/")
        self.timeout = int(self.settings["llm_timeout_seconds"])
        self.retries = int(self.settings["llm_max_retries"])
        self.session = session or requests.Session()
        # OpenCode Go requires a stable conversation/session id so its gateway
        # can route requests and reuse prompt cache.  One LLMClient instance is
        # one logical operation, so a generated id is stable across retries.
        self.session_id = f"ses_{uuid.uuid4().hex}"
        self.last_result: LLMResult | None = None

    def available(self) -> bool:
        return bool(self.api_key and self.base_url)

    def _headers(self) -> dict:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "User-Agent": f"LeadForge/{getattr(config, 'APP_VERSION', '2.1.0')}",
        }
        if "opencode.ai/inference" in self.base_url:
            headers["x-opencode-session"] = self.session_id
        return headers

    def complete(
        self,
        prompt: str,
        *,
        system: str | None = None,
        model: str | None = None,
        max_tokens: int = 800,
        temperature: float = 0.4,
        response_format: dict | None = None,
        timeout: int | None = None,
    ) -> LLMResult:
        if not self.available():
            raise LLMUnavailable("OpenAI is not configured. Add an API key in Settings.")
        if not isinstance(prompt, str) or not prompt.strip():
            raise LLMResponseError("Prompt must be a non-empty string")

        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        payload = {
            "model": model or self.settings["discovery_model"],
            "messages": messages,
            "max_tokens": max(1, int(max_tokens)),
            "temperature": max(0.0, min(2.0, float(temperature))),
        }
        if response_format:
            payload["response_format"] = response_format

        data, latency_ms, attempts = self._post(
            "/chat/completions", payload, timeout or self.timeout
        )
        try:
            choice = data["choices"][0]
            message = choice.get("message") or {}
            text = message.get("content")
        except (KeyError, IndexError, TypeError, AttributeError):
            raise LLMResponseError(
                "The AI provider returned an unexpected response shape"
            ) from None
        if not isinstance(text, str) or not text.strip():
            finish_reason = str(choice.get("finish_reason") or "unknown")
            reasoning = message.get("reasoning_content") or message.get("reasoning")
            if finish_reason == "length":
                raise LLMTokenLimitError(
                    "The AI provider returned no text because the response hit "
                    "the max_tokens limit. Increase Maximum tokens in AI "
                    "Configuration (reasoning models often need 4000-12000; "
                    "LeadForge defaults to 8000)."
                )
            if reasoning:
                raise LLMResponseError(
                    "The AI provider returned reasoning but no final text "
                    f"(finish_reason={finish_reason}). Increase Maximum tokens "
                    "or choose a non-reasoning model."
                )
            raise LLMResponseError(
                "The AI provider returned an empty response "
                f"(finish_reason={finish_reason})."
            )

        usage = data.get("usage") or {}
        result = LLMResult(
            text=text,
            model=str(data.get("model") or payload["model"]),
            latency_ms=latency_ms,
            attempts=attempts,
            usage=usage if isinstance(usage, dict) else {},
        )
        self.last_result = result
        return result

    def structured(
        self,
        prompt: str,
        schema: dict,
        *,
        system: str | None = None,
        model: str | None = None,
        max_tokens: int = 1400,
        temperature: float = 0.2,
        name: str = "result",
    ) -> LLMResult:
        response_format = {
            "type": "json_schema",
            "json_schema": {
                "name": name,
                "strict": True,
                "schema": schema,
            },
        }
        try:
            result = self.complete(
                prompt,
                system=system,
                model=model,
                max_tokens=max_tokens,
                temperature=temperature,
                response_format=response_format,
            )
            parsed = _extract_json(result.text)
            validate_structured(parsed, schema)
        except LLMTokenLimitError:
            # Retrying with JSON mode would spend the same reasoning budget
            # again and still truncate.  Surface the actionable error.
            raise
        except LLMResponseError as first_error:
            # Some compatible gateways and older models do not support
            # json_schema.  Retry once with JSON mode and an explicit schema.
            try:
                fallback_prompt = (
                    f"{prompt}\n\nReturn only valid JSON that matches this schema:\n"
                    f"{json.dumps(schema, ensure_ascii=False)}"
                )
                result = self.complete(
                    fallback_prompt,
                    system=system,
                    model=model,
                    max_tokens=max_tokens,
                    temperature=temperature,
                    response_format={"type": "json_object"},
                )
                parsed = _extract_json(result.text)
                validate_structured(parsed, schema)
            except LLMResponseError:
                raise first_error from None
        result.data = parsed
        self.last_result = result
        return result

    def search_web(
        self,
        query: str,
        *,
        limit: int = 8,
        providers: list[str] | None = None,
    ):
        from llm import web_search

        return web_search.search_web(
            query,
            limit=limit,
            providers=providers,
            settings=self.settings,
            session=self.session,
        )

    def ping(self, model: str | None = None) -> dict:
        result = self.complete(
            "Reply with the single word OK.",
            model=model or self.settings["discovery_model"],
            # Reasoning models can spend many tokens before emitting final text.
            # 8 tokens produced false-negative connection tests on DeepSeek.
            max_tokens=256,
            temperature=0,
        )
        return {
            "ok": True,
            "provider": result.provider,
            "model": result.model,
            "latency_ms": result.latency_ms,
            "attempts": result.attempts,
            "usage": result.usage,
            "message": result.text.strip()[:120],
        }

    def _post(self, path: str, payload: dict, timeout: int) -> tuple[dict, int, int]:
        url = f"{self.base_url}{path}"
        attempts_allowed = max(0, self.retries) + 1
        last_error: LLMError | None = None

        for attempt in range(1, attempts_allowed + 1):
            self._throttle()
            started = time.monotonic()
            try:
                response = self.session.post(
                    url,
                    headers=self._headers(),
                    json=payload,
                    timeout=(5, timeout),
                )
            except requests.exceptions.Timeout:
                latency = int((time.monotonic() - started) * 1000)
                last_error = LLMTimeoutError(
                    f"OpenAI request timed out after {timeout}s"
                )
                self._log_usage(payload.get("model", ""), latency, attempt, "error",
                                last_error.code)
                if attempt < attempts_allowed:
                    time.sleep(self._backoff(attempt))
                    continue
                raise last_error from None
            except requests.exceptions.RequestException as exc:
                latency = int((time.monotonic() - started) * 1000)
                last_error = LLMUnavailable(
                    f"OpenAI is unreachable: {_sanitize(str(exc))}"
                )
                self._log_usage(payload.get("model", ""), latency, attempt, "error",
                                last_error.code)
                if attempt < attempts_allowed:
                    time.sleep(self._backoff(attempt))
                    continue
                raise last_error from None

            latency = int((time.monotonic() - started) * 1000)
            status = response.status_code

            if status in (401, 403):
                error = LLMAuthError(
                    "OpenAI rejected the API key. Check the key in Settings."
                )
                self._log_usage(payload.get("model", ""), latency, attempt, "error",
                                error.code)
                raise error
            if status == 429:
                last_error = LLMRateLimitError(
                    "OpenAI rate limit reached. Try again shortly."
                )
                self._log_usage(payload.get("model", ""), latency, attempt, "error",
                                last_error.code)
                if attempt < attempts_allowed:
                    time.sleep(self._retry_after(response, attempt))
                    continue
                raise last_error
            if status >= 500:
                last_error = LLMResponseError(
                    f"OpenAI returned HTTP {status}. Try again shortly."
                )
                self._log_usage(payload.get("model", ""), latency, attempt, "error",
                                last_error.code)
                if attempt < attempts_allowed:
                    time.sleep(self._backoff(attempt))
                    continue
                raise last_error
            if status >= 400:
                message = self._error_message(response)
                error = LLMResponseError(
                    f"OpenAI rejected the request ({status}): {message}"
                )
                self._log_usage(payload.get("model", ""), latency, attempt, "error",
                                error.code)
                raise error

            try:
                data = response.json()
            except ValueError:
                error = LLMResponseError("OpenAI returned non-JSON content")
                self._log_usage(payload.get("model", ""), latency, attempt, "error",
                                error.code)
                raise error from None

            self._log_usage(
                payload.get("model", ""),
                latency,
                attempt,
                "ok",
                "",
                data.get("usage") if isinstance(data, dict) else None,
            )
            return data, latency, attempt

        if last_error:
            raise last_error
        raise LLMUnavailable("OpenAI request failed")

    def _throttle(self) -> None:
        """Apply the optional per-process request limit from settings.

        A value of 0 disables throttling.  The limiter is intentionally simple:
        it smooths bursts for a local single-user server and never changes the
        bounded retry behaviour.
        """
        try:
            limit = int(self.settings.get("llm_requests_per_minute", 0) or 0)
        except (TypeError, ValueError):
            limit = 0
        if limit <= 0:
            return
        with _request_lock:
            now = time.monotonic()
            cutoff = now - 60.0
            while _request_times and _request_times[0] < cutoff:
                _request_times.pop(0)
            if len(_request_times) >= limit:
                wait = max(0.0, 60.0 - (now - _request_times[0]))
                if wait > 0:
                    time.sleep(min(wait, 60.0))
            _request_times.append(time.monotonic())

    @staticmethod
    def _backoff(attempt: int) -> float:
        return min(2 ** max(0, attempt - 1), 8) + random.uniform(0, 0.25)

    def _retry_after(self, response: requests.Response, attempt: int) -> float:
        header = response.headers.get("Retry-After", "")
        try:
            return max(0.5, min(15.0, float(header)))
        except (TypeError, ValueError):
            return self._backoff(attempt)

    @staticmethod
    def _error_message(response: requests.Response) -> str:
        try:
            data = response.json()
            message = (data.get("error") or {}).get("message") or str(data)
        except ValueError:
            message = response.text
        return _sanitize(message)

    @staticmethod
    def _log_usage(
        model: str,
        latency_ms: int,
        attempts: int,
        status: str,
        error_code: str = "",
        usage: dict | None = None,
    ) -> None:
        record = {
            "timestamp": normalization.utc_now_iso(),
            "provider": "openai",
            "model": model,
            "latency_ms": latency_ms,
            "attempts": attempts,
            "status": status,
            "error_code": error_code,
            "usage": usage or {},
        }
        try:
            log_dir = config.LOG_DIR
            log_dir.mkdir(parents=True, exist_ok=True)
            with _usage_lock:
                with (log_dir / "llm_usage.jsonl").open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        except OSError:
            pass
