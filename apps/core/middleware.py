import re
import time
import uuid
from contextvars import ContextVar
from typing import Any

from django.db import connection

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")
_REQUEST_ID = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")


class RequestIdMiddleware:
    def __init__(self, get_response: Any) -> None:
        self.get_response = get_response

    def __call__(self, request: Any) -> Any:
        candidate = request.headers.get("X-Request-ID", "")
        request_id = candidate if _REQUEST_ID.fullmatch(candidate) else uuid.uuid4().hex
        request.id = request_id
        token = request_id_var.set(request_id)
        try:
            response = self.get_response(request)
            response["X-Request-ID"] = request_id
            return response
        finally:
            request_id_var.reset(token)


class ServerTiming:
    def __init__(self) -> None:
        self.database_ms = 0.0
        self.marks: list[tuple[str, float]] = []

    def add(self, name: str, duration_ms: float) -> None:
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", name):
            raise ValueError("Server-Timing metric names must be valid tokens.")
        if duration_ms < 0:
            raise ValueError("Server-Timing durations cannot be negative.")
        self.marks.append((name, duration_ms))

    def execute(
        self,
        execute: Any,
        sql: str,
        params: Any,
        many: bool,
        context: dict[str, Any],
    ) -> Any:
        started = time.perf_counter()
        try:
            return execute(sql, params, many, context)
        finally:
            self.database_ms += (time.perf_counter() - started) * 1000


class ServerTimingMiddleware:
    def __init__(self, get_response: Any) -> None:
        self.get_response = get_response

    def __call__(self, request: Any) -> Any:
        timing = ServerTiming()
        request.server_timing = timing
        started = time.perf_counter()
        with connection.execute_wrapper(timing.execute):
            response = self.get_response(request)
        elapsed_ms = (time.perf_counter() - started) * 1000
        entries = [
            f"db;dur={timing.database_ms:.1f}",
            f"app;dur={elapsed_ms:.1f}",
            *(f"{name};dur={duration:.1f}" for name, duration in timing.marks),
        ]
        response["Server-Timing"] = ", ".join(entries)
        return response
