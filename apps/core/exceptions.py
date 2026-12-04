from collections.abc import Mapping
from typing import Any

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.http import Http404
from rest_framework import status
from rest_framework.exceptions import (
    APIException,
    AuthenticationFailed,
    NotAuthenticated,
    NotFound,
    PermissionDenied,
    Throttled,
    ValidationError,
)
from rest_framework.response import Response
from rest_framework.views import exception_handler


class DomainError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        status_code: int,
        details: Mapping[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = dict(details or {})


class RoomEnded(DomainError):
    def __init__(self) -> None:
        super().__init__("ROOM_ENDED", "This room has ended.", status.HTTP_409_CONFLICT)


class StaleTrack(DomainError):
    def __init__(self) -> None:
        super().__init__("STALE_TRACK", "The current track has changed.", status.HTTP_409_CONFLICT)


class DuplicateInQueue(DomainError):
    def __init__(self) -> None:
        super().__init__(
            "DUPLICATE_IN_QUEUE", "This track is already in the queue.", status.HTTP_409_CONFLICT
        )


class QueueCapReached(DomainError):
    def __init__(self) -> None:
        super().__init__(
            "QUEUE_CAP_REACHED",
            "You have reached the active queue limit for this room.",
            status.HTTP_422_UNPROCESSABLE_ENTITY,
        )


class SelfVote(DomainError):
    def __init__(self) -> None:
        super().__init__(
            "SELF_VOTE",
            "You cannot vote on a track you added.",
            status.HTTP_422_UNPROCESSABLE_ENTITY,
        )


class PinLimit(DomainError):
    def __init__(self) -> None:
        super().__init__(
            "PIN_LIMIT",
            "This room has reached its pin limit.",
            status.HTTP_422_UNPROCESSABLE_ENTITY,
        )


class ForbiddenRole(DomainError):
    def __init__(self) -> None:
        super().__init__(
            "FORBIDDEN_ROLE",
            "Your room role does not allow this action.",
            status.HTTP_403_FORBIDDEN,
        )


class NotAMember(DomainError):
    def __init__(self) -> None:
        super().__init__(
            "NOT_A_MEMBER", "You are not a member of this room.", status.HTTP_403_FORBIDDEN
        )


def _plain(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def api_exception_handler(exc: Exception, context: dict[str, Any]) -> Response | None:
    if isinstance(exc, Http404):
        exc = NotFound()
    elif isinstance(exc, DjangoPermissionDenied):
        exc = PermissionDenied()

    if isinstance(exc, DomainError):
        return Response(
            {
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "details": _plain(exc.details),
                }
            },
            status=exc.status_code,
        )

    response = exception_handler(exc, context)
    if response is None:
        return None

    if isinstance(exc, ValidationError):
        code, message, details = (
            "VALIDATION_ERROR",
            "The request contains invalid data.",
            _plain(response.data),
        )
    elif isinstance(exc, (NotAuthenticated, AuthenticationFailed)):
        code, message, details = "NOT_AUTHENTICATED", "Authentication is required.", {}
        response.status_code = status.HTTP_401_UNAUTHORIZED
    elif isinstance(exc, PermissionDenied):
        detail = str(response.data.get("detail", ""))
        if detail.startswith("CSRF Failed:"):
            code, message, details = "CSRF_FAILED", "CSRF verification failed.", {}
        else:
            code, message, details = "FORBIDDEN_ROLE", "You do not have permission to do this.", {}
    elif isinstance(exc, NotFound):
        code, message, details = "NOT_FOUND", "The requested resource was not found.", {}
    elif isinstance(exc, Throttled):
        code, message, details = "THROTTLED", "Too many requests. Please try again later.", {}
        if exc.wait is not None:
            details = {"wait_seconds": exc.wait}
    elif isinstance(exc, APIException):
        code = str(exc.default_code).upper()
        message = str(response.data.get("detail", "The request could not be completed."))
        details = {}
    else:
        code, message, details = "API_ERROR", "The request could not be completed.", {}

    response.data = {
        "error": {
            "code": code,
            "message": message,
            "details": details,
        }
    }
    return response
