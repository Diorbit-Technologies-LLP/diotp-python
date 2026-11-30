"""Exceptions raised by the DiOTP client.

Every exception derives from :class:`DiOTPError`. Errors returned by the API carry the
stable ``code`` from the error envelope, the HTTP ``status``, the human ``message`` and the
``request_id`` (also sent as the ``X-Request-Id`` response header). Branch on ``code``.

Layout::

    DiOTPError
    +-- ConfigurationError        no API key, or an invalid client setting
    +-- AuthenticationError       401 unauthorized
    +-- PermissionDeniedError     403 account_suspended (and any other 403 except trial_restricted)
    +-- InsufficientBalanceError  402 insufficient_balance (and any other 402 except trial_used_up)
    +-- TrialError                test-mode errors: 402 trial_used_up, 403 trial_restricted,
    |                             429 test_limit
    +-- ValidationError           422 invalid_request, template_not_available (any other 422 or 400)
    |   +-- InvalidCodeError      400 invalid_code
    +-- NotFoundError             404 not_found
    +-- ConflictError             409 already_verified, not_pending, idempotency_key_reused,
    |                             channel_not_enabled
    +-- ExpiredError              410 expired
    +-- RateLimitError            429 resend_cooldown, phone_hourly_limit, phone_daily_limit,
    |                             api_key_minute_limit, rate_limited, too_many_attempts
    +-- ServerError               5xx, including 503 sending_unavailable
    +-- NetworkError              no response: timeout, DNS failure, connection reset
    +-- WebhookSignatureError     a webhook failed verification

``TrialError`` is deliberately its own branch: the three test-mode errors share a cause (the
account is in test mode) and a fix (send to your own number, or go live), even though their
HTTP statuses differ. Read ``status`` or ``code`` to tell them apart.
"""

from __future__ import annotations

from typing import Optional

__all__ = [
    "AuthenticationError",
    "ConfigurationError",
    "ConflictError",
    "DiOTPError",
    "ExpiredError",
    "InsufficientBalanceError",
    "InvalidCodeError",
    "NetworkError",
    "NotFoundError",
    "PermissionDeniedError",
    "RateLimitError",
    "ServerError",
    "TrialError",
    "ValidationError",
    "WebhookSignatureError",
]


class DiOTPError(Exception):
    """Base class for every error raised by this package.

    Attributes:
        message: A sentence for people. Its wording can change.
        code: The stable, machine-readable error code, such as ``invalid_code``. ``None`` for
            errors raised before a response (configuration, network, webhook).
        status: The HTTP status, or ``None`` when there was no response.
        request_id: The id of the HTTP request, to quote to support. ``None`` when unknown.
    """

    def __init__(
        self,
        message: str,
        *,
        code: Optional[str] = None,
        status: Optional[int] = None,
        request_id: Optional[str] = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status = status
        self.request_id = request_id

    def __str__(self) -> str:
        parts = []
        if self.status is not None:
            parts.append(str(self.status))
        if self.code:
            parts.append(self.code)
        prefix = " ".join(parts)
        suffix = f" (request_id={self.request_id})" if self.request_id else ""
        return f"{prefix}: {self.message}{suffix}" if prefix else f"{self.message}{suffix}"

    def __repr__(self) -> str:
        return (
            f"{type(self).__name__}(message={self.message!r}, code={self.code!r}, "
            f"status={self.status!r}, request_id={self.request_id!r})"
        )


class ConfigurationError(DiOTPError):
    """The client is not configured correctly, for example no API key was found."""


class AuthenticationError(DiOTPError):
    """401: the Authorization header is missing, or the API key is wrong or revoked."""


class PermissionDeniedError(DiOTPError):
    """403: the account may not do this, for example ``account_suspended``."""


class InsufficientBalanceError(DiOTPError):
    """402 ``insufficient_balance``: the live wallet holds less than the price of one message."""


class TrialError(DiOTPError):
    """A test-mode error: 402 ``trial_used_up``, 403 ``trial_restricted`` or 429 ``test_limit``."""


class ValidationError(DiOTPError):
    """422 ``invalid_request`` or ``template_not_available``: fix the request and send again."""


class InvalidCodeError(ValidationError):
    """400 ``invalid_code``: the code does not match. Each wrong try uses one of five attempts."""


class NotFoundError(DiOTPError):
    """404 ``not_found``: the request_id is unknown to your account."""


class ConflictError(DiOTPError):
    """409: ``already_verified``, ``not_pending``, ``idempotency_key_reused`` or
    ``channel_not_enabled``."""


class ExpiredError(DiOTPError):
    """410 ``expired``: more than five minutes passed since the code was sent."""


class RateLimitError(DiOTPError):
    """429: a rate limit was reached. Nothing was sent and nothing was charged.

    Attributes:
        retry_after: Seconds to wait, from the ``Retry-After`` response header, or ``None``
            when the header is absent. The API does not send this header today.
    """

    def __init__(
        self,
        message: str,
        *,
        code: Optional[str] = None,
        status: Optional[int] = None,
        request_id: Optional[str] = None,
        retry_after: Optional[int] = None,
    ) -> None:
        super().__init__(message, code=code, status=status, request_id=request_id)
        self.retry_after = retry_after


class ServerError(DiOTPError):
    """5xx: the API could not complete the request, for example 503 ``sending_unavailable``."""


class NetworkError(DiOTPError):
    """No response was received: a timeout, a DNS failure or a dropped connection."""


class WebhookSignatureError(DiOTPError):
    """A webhook's signature or timestamp is missing, wrong or outside the tolerance."""
