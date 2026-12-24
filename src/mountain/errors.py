"""Exceptions raised by the Mountain SDK."""

from __future__ import annotations


class MountainError(Exception):
    """Base class for every error this library raises on purpose."""


class APIError(MountainError):
    """The API answered with an error status.

    ``status`` is the HTTP status, ``code`` the machine-readable error code from the
    response (for example ``unauthorized`` or ``missing_scope``) and ``message`` the
    human-readable text.
    """

    def __init__(self, status: int, code: str, message: str, retry_after: float | None = None) -> None:
        super().__init__(f"{status} {code}: {message}")
        self.status = status
        self.code = code
        self.message = message
        self.retry_after = retry_after


class GatewayError(MountainError):
    """The gateway refused the connection or sent something this client cannot use."""
