"""Typed results returned by the DiOTP client. All are immutable (frozen) dataclasses.

Each model keeps the decoded JSON it was built from in ``raw``, so fields added to the API
later are still reachable before this package names them.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Mapping, Optional

__all__ = [
    "Account",
    "AccountClient",
    "AccountKey",
    "SendResult",
    "Usage",
    "VerifyResult",
    "WebhookEvent",
]


def _parse_datetime(value: Any) -> datetime:
    """Parse an ISO 8601 timestamp. Accepts a trailing ``Z`` on Python 3.9 and 3.10."""
    text = str(value)
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    return datetime.fromisoformat(text)


def _opt_str(value: Any) -> Optional[str]:
    return None if value is None else str(value)


@dataclass(frozen=True)
class SendResult:
    """The response to ``POST /otp/send``.

    Attributes:
        request_id: The id of this OTP request. Pass it to ``verify_otp``.
        channel: The channel the code was sent on: ``sms`` or ``whatsapp``.
        expires_at: When the code stops working, 5 minutes after sending (timezone aware).
        idempotency_key: The ``Idempotency-Key`` this send used, generated or your own.
    """

    request_id: str
    channel: str
    expires_at: datetime
    idempotency_key: Optional[str] = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_dict(
        cls, data: Mapping[str, Any], idempotency_key: Optional[str] = None
    ) -> SendResult:
        return cls(
            request_id=str(data["request_id"]),
            channel=str(data["channel"]),
            expires_at=_parse_datetime(data["expires_at"]),
            idempotency_key=idempotency_key,
            raw=dict(data),
        )


@dataclass(frozen=True)
class VerifyResult:
    """The response to ``POST /otp/verify``. A result means the code matched.

    Attributes:
        request_id: The OTP request that was verified.
        verified: Always ``True``; any failure raises an exception instead.
        verified_at: When the code was verified (timezone aware).
    """

    request_id: str
    verified: bool
    verified_at: datetime
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> VerifyResult:
        return cls(
            request_id=str(data["request_id"]),
            verified=bool(data["verified"]),
            verified_at=_parse_datetime(data["verified_at"]),
            raw=dict(data),
        )


@dataclass(frozen=True)
class AccountClient:
    """The account an API key belongs to.

    Attributes:
        id: Your account id.
        name: Your account name.
        status: ``trial`` (test mode), ``pending_review`` (asked to go live, being checked;
            test-mode rules still apply), ``live`` or ``suspended``.
    """

    id: int
    name: str
    status: str


@dataclass(frozen=True)
class AccountKey:
    """The API key a request was made with. Only the last four characters are returned."""

    id: int
    name: str
    last_four: str


@dataclass(frozen=True)
class Account:
    """The response to ``GET /me``: the account and the key the request was made with."""

    client: AccountClient
    key: AccountKey
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Account:
        c, k = data["client"], data["key"]
        return cls(
            client=AccountClient(id=int(c["id"]), name=str(c["name"]), status=str(c["status"])),
            key=AccountKey(id=int(k["id"]), name=str(k["name"]), last_four=str(k["last_four"])),
            raw=dict(data),
        )


@dataclass(frozen=True)
class Usage:
    """The response to ``GET /usage``: one calendar month.

    Attributes:
        period: The month, as ``YYYY-MM``.
        attempts: Sends attempted in the month.
        accepted: Sends accepted for delivery.
        billable_units: Messages charged.
        amount: The amount charged for the month in rupees, as a decimal string such as
            ``"16.00"``. It is kept a string so no precision is lost; use
            ``decimal.Decimal(usage.amount)`` for arithmetic.
    """

    period: str
    attempts: int
    accepted: int
    billable_units: int
    amount: str
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Usage:
        return cls(
            period=str(data["period"]),
            attempts=int(data["attempts"]),
            accepted=int(data["accepted"]),
            billable_units=int(data["billable_units"]),
            amount=str(data["amount"]),
            raw=dict(data),
        )


@dataclass(frozen=True)
class WebhookEvent:
    """A verified webhook delivery.

    Attributes:
        event: ``otp.sent``, ``otp.delivered``, ``otp.failed`` or ``otp.verified``.
        created_at: When the event was created (timezone aware).
        request_id: The OTP request the event is about.
        channel: The channel, on ``otp.sent``, ``otp.delivered`` and ``otp.failed``.
        status: ``delivered`` or ``failed``, on ``otp.delivered`` and ``otp.failed``.
    """

    event: str
    created_at: datetime
    request_id: Optional[str] = None
    channel: Optional[str] = None
    status: Optional[str] = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> WebhookEvent:
        return cls(
            event=str(data["event"]),
            created_at=_parse_datetime(data["created_at"]),
            request_id=_opt_str(data.get("request_id")),
            channel=_opt_str(data.get("channel")),
            status=_opt_str(data.get("status")),
            raw=dict(data),
        )
