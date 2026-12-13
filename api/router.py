"""Small regex router for the new LeadForge API.

Legacy handlers remain in ``web_app.py`` during the migration.  This router is
used first for new routes and returns ``None`` when no route matches, allowing
the legacy dispatch to run untouched.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Callable

from api.common import ApiError, RequestContext

log = logging.getLogger("leadforge.api")


@dataclass(frozen=True)
class Route:
    method: str
    pattern: re.Pattern
    handler: Callable[[RequestContext], dict | tuple[int, dict]]


def _compile(path: str) -> re.Pattern:
    escaped = re.escape(path)
    escaped = re.sub(r"\\\{([a-zA-Z_][a-zA-Z0-9_]*)\\\}", r"(?P<\1>[^/]+)", escaped)
    return re.compile(f"^{escaped}$")


class Router:
    def __init__(self):
        self.routes: list[Route] = []

    def add(self, method: str, path: str,
            handler: Callable[[RequestContext], dict | tuple[int, dict]]) -> None:
        self.routes.append(Route(method.upper(), _compile(path), handler))

    def dispatch(self, ctx: RequestContext) -> tuple[int, dict] | None:
        allowed: set[str] = set()
        for route in self.routes:
            match = route.pattern.match(ctx.path)
            if not match:
                continue
            allowed.add(route.method)
            if route.method != ctx.method.upper():
                continue
            ctx.path_params = match.groupdict()  # type: ignore[attr-defined]
            try:
                result = route.handler(ctx)
            except ApiError as exc:
                return exc.status, exc.payload()
            except Exception:
                log.exception("Unhandled API error on %s %s", ctx.method, ctx.path)
                return 500, {
                    "ok": False,
                    "error": "Internal server error",
                    "code": "INTERNAL_ERROR",
                }
            if isinstance(result, tuple) and len(result) == 2:
                return int(result[0]), result[1]
            return 200, result
        if allowed:
            return 405, {
                "ok": False,
                "error": "Method not allowed",
                "code": "METHOD_NOT_ALLOWED",
                "details": {"allowed": sorted(allowed)},
            }
        return None
