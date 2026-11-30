"""Synchronous and asynchronous DiOTP API clients."""

from __future__ import annotations

import asyncio
import email.utils
import json
import math
import os
import random
import time
import uuid
from datetime import datetime, timezone
from types import TracebackType
from typing import Any, Callable, Literal, Mapping, Optional

import httpx

from ._version import __version__
from .errors import (
    AuthenticationError,
    ConfigurationError,
    ConflictError,
    DiOTPError,
    ExpiredError,
    InsufficientBalanceError,
    InvalidCodeError,
    NetworkError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitError,
    ServerError,
    TrialError,
    ValidationError,
)
from .models import Account, SendResult, Usage, VerifyResult

__all__ = ["DEFAULT_BASE_URL", "AsyncDiOTP", "Channel", "DiOTP"]

DEFAULT_BASE_URL = "https://api-diotp.diorbit.com/v1"
DEFAULT_TIMEOUT = 10.0
DEFAULT_MAX_RETRIES = 2
API_KEY_ENV = "DIOTP_API_KEY"
USER_AGENT = f"diotp-python/{__version__}"

BACKOFF_BASE = 0.5
BACKOFF_FACTOR = 2.0
BACKOFF_CAP = 8.0

TEST_MODE_STATUSES = frozenset({"trial", "pending_review"})
_TRIAL_CODES = frozenset({"trial_used_up", "trial_restricted", "test_limit"})
_VERIFY_RETRY_STATUSES = frozenset({502, 503, 504})

Channel = Literal["sms", "whatsapp"]


def _mask(api_key: str) -> str:
    return f"dio_...{api_key[-4:]}" if len(api_key) >= 8 else "dio_...****"


def _parse_retry_after(value: Optional[str]) -> Optional[int]:
    """Seconds from a Retry-After header (delta-seconds or HTTP-date), or None."""
    if value is None or not value.strip():
        return None
    value = value.strip()
    if value.isdigit():
        return int(value)
    try:
        when = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return max(0, math.ceil((when - datetime.now(timezone.utc)).total_seconds()))


def _error_class(status: int, code: Optional[str]) -> type[DiOTPError]:
    if code in _TRIAL_CODES:
        return TrialError
    if code == "invalid_code":
        return InvalidCodeError
    if status == 401:
        return AuthenticationError
    if status == 402:
        return InsufficientBalanceError
    if status == 403:
        return PermissionDeniedError
    if status == 404:
        return NotFoundError
    if status == 409:
        return ConflictError
    if status == 410:
        return ExpiredError
    if status in (400, 422):
        return ValidationError
    if status == 429:
        return RateLimitError
    if status >= 500:
        return ServerError
    return DiOTPError


def _error_from_response(response: httpx.Response) -> DiOTPError:
    status = response.status_code
    code: Optional[str] = None
    message: Optional[str] = None
    request_id: Optional[str] = response.headers.get("x-request-id")
    try:
        body = response.json()
    except ValueError:
        body = None
    if isinstance(body, dict) and isinstance(body.get("error"), dict):
        err = body["error"]
        code = str(err["code"]) if err.get("code") is not None else None
        message = str(err["message"]) if err.get("message") is not None else None
        if err.get("request_id"):
            request_id = str(err["request_id"])
    if code is None:
        code = f"http_{status}"
    if message is None:
        message = f"HTTP {status} {response.reason_phrase}".strip()
    cls = _error_class(status, code)
    if cls is RateLimitError:
        return RateLimitError(
            message,
            code=code,
            status=status,
            request_id=request_id,
            retry_after=_parse_retry_after(response.headers.get("retry-after")),
        )
    return cls(message, code=code, status=status, request_id=request_id)


def _decode(response: httpx.Response) -> Mapping[str, Any]:
    try:
        data = response.json()
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise DiOTPError(
            "the API returned a response that is not a JSON object",
            code="invalid_response",
            status=response.status_code,
            request_id=response.headers.get("x-request-id"),
        )
    return data


def _send_body(
    to: str, country_code: int, channel: str, purpose: str, template: Optional[str]
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "to": to,
        "country_code": country_code,
        "channel": channel,
        "purpose": purpose,
    }
    if template is not None:
        body["template"] = template
    return body


class _BaseClient:
    """Configuration and retry policy shared by the sync and async clients."""

    def __init__(
        self,
        api_key: Optional[str],
        base_url: str,
        timeout: float,
        max_retries: int,
    ) -> None:
        key = api_key if api_key is not None else os.environ.get(API_KEY_ENV)
        if not key:
            raise ConfigurationError(
                f"No DiOTP API key. Pass api_key=... or set the {API_KEY_ENV} environment variable."
            )
        if max_retries < 0:
            raise ConfigurationError("max_retries must be 0 or more")
        self._api_key = key
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.max_retries = max_retries

    def __repr__(self) -> str:
        return (
            f"{type(self).__name__}(api_key={_mask(self._api_key)!r}, "
            f"base_url={self.base_url!r}, timeout={self.timeout!r}, "
            f"max_retries={self.max_retries!r})"
        )

    def _headers(self, idempotency_key: Optional[str] = None) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
        }
        if idempotency_key is not None:
            headers["Idempotency-Key"] = idempotency_key
        return headers

    def _url(self, path: str) -> str:
        return f"{self.base_url}{path}"

    @staticmethod
    def _should_retry_status(status: int, verify: bool) -> bool:
        if verify:
            return status in _VERIFY_RETRY_STATUSES
        return status >= 500

    @staticmethod
    def _backoff(attempt: int) -> float:
        """Full-jitter exponential backoff: uniform(0, min(cap, base * factor**attempt))."""
        return random.uniform(0, min(BACKOFF_CAP, BACKOFF_BASE * BACKOFF_FACTOR**attempt))  # noqa: S311

    @staticmethod
    def _network_error(exc: httpx.TransportError) -> NetworkError:
        kind = "timed out" if isinstance(exc, httpx.TimeoutException) else "failed"
        return NetworkError(f"the request to the DiOTP API {kind}: {type(exc).__name__}")


class DiOTP(_BaseClient):
    """Synchronous client for the DiOTP OTP API.

    Args:
        api_key: Your API key. Defaults to the ``DIOTP_API_KEY`` environment variable.
        base_url: The API base URL. Defaults to ``https://api-diotp.diorbit.com/v1``.
        timeout: Seconds to wait for each HTTP attempt. Defaults to 10.
        max_retries: Automatic retries on network errors and 5xx responses. Defaults to 2;
            0 disables retries. 4xx responses (including 429) are never retried.
        http_client: An ``httpx.Client`` to use instead of the one the client creates. You own
            it: ``close()`` does not close a client you pass in.

    Raises:
        ConfigurationError: No API key was passed and ``DIOTP_API_KEY`` is not set.

    Use it as a context manager, or call ``close()`` when done::

        with DiOTP() as client:
            otp = client.send_otp("9876543210")
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = DEFAULT_TIMEOUT,
        max_retries: int = DEFAULT_MAX_RETRIES,
        http_client: Optional[httpx.Client] = None,
    ) -> None:
        super().__init__(api_key, base_url, timeout, max_retries)
        self._owns_client = http_client is None
        self._client = http_client if http_client is not None else httpx.Client()
        self._sleep: Callable[[float], None] = time.sleep

    def __enter__(self) -> DiOTP:
        return self

    def __exit__(
        self,
        exc_type: Optional[type[BaseException]],
        exc: Optional[BaseException],
        tb: Optional[TracebackType],
    ) -> None:
        self.close()

    def close(self) -> None:
        """Close the underlying HTTP client, unless it was passed in."""
        if self._owns_client:
            self._client.close()

    def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: Optional[Mapping[str, Any]] = None,
        params: Optional[Mapping[str, str]] = None,
        idempotency_key: Optional[str] = None,
        verify: bool = False,
    ) -> Mapping[str, Any]:
        content = json.dumps(json_body).encode() if json_body is not None else None
        headers = self._headers(idempotency_key)
        if content is not None:
            headers["Content-Type"] = "application/json"
        attempt = 0
        while True:
            try:
                response = self._client.request(
                    method,
                    self._url(path),
                    content=content,
                    params=params,
                    headers=headers,
                    timeout=self.timeout,
                )
            except httpx.TransportError as exc:
                if attempt < self.max_retries:
                    self._sleep(self._backoff(attempt))
                    attempt += 1
                    continue
                raise self._network_error(exc) from exc
            if response.is_success:
                return _decode(response)
            if attempt < self.max_retries and self._should_retry_status(
                response.status_code, verify
            ):
                self._sleep(self._backoff(attempt))
                attempt += 1
                continue
            raise _error_from_response(response)

    def send_otp(
        self,
        to: str,
        *,
        country_code: int = 91,
        channel: Channel = "sms",
        purpose: str = "login",
        template: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> SendResult:
        """Send an OTP to a mobile number (``POST /otp/send``).

        Args:
            to: The mobile number, digits only, 6 to 15 digits. For India, the 10-digit number
                without +91.
            country_code: The country calling code, without +. Defaults to 91.
            channel: ``"sms"`` (default) or ``"whatsapp"``. WhatsApp must be switched on for
                the account, otherwise ``ConflictError`` ``channel_not_enabled``.
            purpose: A free label for your own reporting, such as login or signup.
            template: Optional template id from the Templates page in the dashboard.
            idempotency_key: Optional ``Idempotency-Key``. A random UUID v4 is generated when
                omitted. The same key is reused on this call's automatic retries, so a retry
                never sends a second code.

        Returns:
            SendResult with the ``request_id`` to pass to ``verify_otp``.
        """
        key = idempotency_key if idempotency_key is not None else str(uuid.uuid4())
        data = self._request(
            "POST",
            "/otp/send",
            json_body=_send_body(to, country_code, channel, purpose, template),
            idempotency_key=key,
        )
        return SendResult.from_dict(data, idempotency_key=key)

    def resend_otp(
        self,
        to: str,
        *,
        country_code: int = 91,
        channel: Channel = "sms",
        purpose: str = "login",
        template: Optional[str] = None,
    ) -> SendResult:
        """Send a new code to the same number. A convenience over ``POST /otp/send``.

        There is no resend endpoint. This sends a brand-new code with a NEW
        ``Idempotency-Key`` and returns a NEW ``request_id``; verify against that one. The
        API allows one code to the same number every 30 seconds: call this sooner and it
        raises ``RateLimitError`` with code ``resend_cooldown``. Show a 30-second resend timer
        in your app.
        """
        return self.send_otp(
            to,
            country_code=country_code,
            channel=channel,
            purpose=purpose,
            template=template,
            idempotency_key=str(uuid.uuid4()),
        )

    def verify_otp(self, request_id: str, code: str) -> VerifyResult:
        """Check the code the user typed (``POST /otp/verify``).

        Returns a VerifyResult when the code matches; every failure raises, for example
        ``InvalidCodeError``, ``ExpiredError`` or ``RateLimitError`` ``too_many_attempts``.

        The server counts every verify attempt (five per request), so this method retries
        only on network errors and 502, 503 and 504, never on other 5xx responses.
        """
        data = self._request(
            "POST",
            "/otp/verify",
            json_body={"request_id": request_id, "code": code},
            verify=True,
        )
        return VerifyResult.from_dict(data)

    def me(self) -> Account:
        """Return the account and API key the client uses (``GET /me``)."""
        return Account.from_dict(self._request("GET", "/me"))

    def usage(self, period: Optional[str] = None) -> Usage:
        """Return usage for one month (``GET /usage``).

        Args:
            period: The month as ``YYYY-MM``. Defaults to the current month.
        """
        params = {"period": period} if period is not None else None
        return Usage.from_dict(self._request("GET", "/usage", params=params))

    def is_test_mode(self) -> bool:
        """True when the account status is ``trial`` or ``pending_review``.

        In test mode codes go only to the number verified at sign-up. A live account that
        was switched back to test mode in the dashboard still reports ``live``, so this
        returns False for it.
        """
        return self.me().client.status in TEST_MODE_STATUSES


class AsyncDiOTP(_BaseClient):
    """Asynchronous client for the DiOTP OTP API, with the same methods as :class:`DiOTP`.

    Args:
        api_key: Your API key. Defaults to the ``DIOTP_API_KEY`` environment variable.
        base_url: The API base URL. Defaults to ``https://api-diotp.diorbit.com/v1``.
        timeout: Seconds to wait for each HTTP attempt. Defaults to 10.
        max_retries: Automatic retries on network errors and 5xx responses. Defaults to 2;
            0 disables retries.
        http_client: An ``httpx.AsyncClient`` to use. You own it: ``aclose()`` does not close
            a client you pass in.

    Use it as an async context manager, or call ``await aclose()`` when done::

        async with AsyncDiOTP() as client:
            otp = await client.send_otp("9876543210")
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = DEFAULT_TIMEOUT,
        max_retries: int = DEFAULT_MAX_RETRIES,
        http_client: Optional[httpx.AsyncClient] = None,
    ) -> None:
        super().__init__(api_key, base_url, timeout, max_retries)
        self._owns_client = http_client is None
        self._client = http_client if http_client is not None else httpx.AsyncClient()
        self._sleep: Callable[[float], Any] = asyncio.sleep

    async def __aenter__(self) -> AsyncDiOTP:
        return self

    async def __aexit__(
        self,
        exc_type: Optional[type[BaseException]],
        exc: Optional[BaseException],
        tb: Optional[TracebackType],
    ) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        """Close the underlying HTTP client, unless it was passed in."""
        if self._owns_client:
            await self._client.aclose()

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: Optional[Mapping[str, Any]] = None,
        params: Optional[Mapping[str, str]] = None,
        idempotency_key: Optional[str] = None,
        verify: bool = False,
    ) -> Mapping[str, Any]:
        content = json.dumps(json_body).encode() if json_body is not None else None
        headers = self._headers(idempotency_key)
        if content is not None:
            headers["Content-Type"] = "application/json"
        attempt = 0
        while True:
            try:
                response = await self._client.request(
                    method,
                    self._url(path),
                    content=content,
                    params=params,
                    headers=headers,
                    timeout=self.timeout,
                )
            except httpx.TransportError as exc:
                if attempt < self.max_retries:
                    await self._sleep(self._backoff(attempt))
                    attempt += 1
                    continue
                raise self._network_error(exc) from exc
            if response.is_success:
                return _decode(response)
            if attempt < self.max_retries and self._should_retry_status(
                response.status_code, verify
            ):
                await self._sleep(self._backoff(attempt))
                attempt += 1
                continue
            raise _error_from_response(response)

    async def send_otp(
        self,
        to: str,
        *,
        country_code: int = 91,
        channel: Channel = "sms",
        purpose: str = "login",
        template: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> SendResult:
        """Send an OTP to a mobile number. See :meth:`DiOTP.send_otp`."""
        key = idempotency_key if idempotency_key is not None else str(uuid.uuid4())
        data = await self._request(
            "POST",
            "/otp/send",
            json_body=_send_body(to, country_code, channel, purpose, template),
            idempotency_key=key,
        )
        return SendResult.from_dict(data, idempotency_key=key)

    async def resend_otp(
        self,
        to: str,
        *,
        country_code: int = 91,
        channel: Channel = "sms",
        purpose: str = "login",
        template: Optional[str] = None,
    ) -> SendResult:
        """Send a new code to the same number. A convenience over ``POST /otp/send``.

        There is no resend endpoint. This sends a brand-new code with a NEW
        ``Idempotency-Key`` and returns a NEW ``request_id``. Wait for the 30-second cooldown
        first, otherwise it raises ``RateLimitError`` with code ``resend_cooldown``.
        """
        return await self.send_otp(
            to,
            country_code=country_code,
            channel=channel,
            purpose=purpose,
            template=template,
            idempotency_key=str(uuid.uuid4()),
        )

    async def verify_otp(self, request_id: str, code: str) -> VerifyResult:
        """Check the code the user typed. See :meth:`DiOTP.verify_otp`.

        Retries only on network errors and 502, 503 and 504, because the server counts
        every verify attempt.
        """
        data = await self._request(
            "POST",
            "/otp/verify",
            json_body={"request_id": request_id, "code": code},
            verify=True,
        )
        return VerifyResult.from_dict(data)

    async def me(self) -> Account:
        """Return the account and API key the client uses (``GET /me``)."""
        return Account.from_dict(await self._request("GET", "/me"))

    async def usage(self, period: Optional[str] = None) -> Usage:
        """Return usage for one month (``GET /usage``); ``period`` is ``YYYY-MM``."""
        params = {"period": period} if period is not None else None
        return Usage.from_dict(await self._request("GET", "/usage", params=params))

    async def is_test_mode(self) -> bool:
        """True when the account status is ``trial`` or ``pending_review``."""
        return (await self.me()).client.status in TEST_MODE_STATUSES
