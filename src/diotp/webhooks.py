"""Verify DiOTP webhook deliveries.

Each delivery is a POST with these headers:

- ``X-Diorbit-Timestamp``: Unix seconds when the delivery was signed.
- ``X-Diorbit-Signature``: lowercase hex HMAC-SHA256 of ``"{timestamp}.{raw_body}"``, keyed with
  your endpoint's signing secret (``whsec_...``).
- ``X-Diorbit-Event``: the event name.

Always verify against the raw request body exactly as received, before parsing it.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from typing import Mapping, Optional, Union

from .errors import WebhookSignatureError
from .models import WebhookEvent

__all__ = [
    "DEFAULT_TOLERANCE",
    "EVENT_HEADER",
    "SIGNATURE_HEADER",
    "TIMESTAMP_HEADER",
    "compute_signature",
    "verify_webhook",
    "verify_webhook_headers",
]

SIGNATURE_HEADER = "X-Diorbit-Signature"
TIMESTAMP_HEADER = "X-Diorbit-Timestamp"
EVENT_HEADER = "X-Diorbit-Event"
DEFAULT_TOLERANCE = 300


def _as_bytes(value: Union[bytes, str]) -> bytes:
    return value.encode("utf-8") if isinstance(value, str) else bytes(value)


def compute_signature(raw_body: Union[bytes, str], timestamp: Union[str, int], secret: str) -> str:
    """Return the lowercase hex signature DiOTP sends for this body and timestamp."""
    message = str(timestamp).encode("utf-8") + b"." + _as_bytes(raw_body)
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def verify_webhook(
    raw_body: Union[bytes, str],
    signature: str,
    timestamp: Union[str, int],
    secret: str,
    tolerance: int = DEFAULT_TOLERANCE,
    *,
    now: Optional[float] = None,
) -> WebhookEvent:
    """Verify a webhook and return the parsed event.

    Args:
        raw_body: The request body exactly as received (bytes preferred).
        signature: The ``X-Diorbit-Signature`` header.
        timestamp: The ``X-Diorbit-Timestamp`` header, Unix seconds.
        secret: Your webhook endpoint's signing secret.
        tolerance: The largest allowed difference, in seconds, between the timestamp and
            now. Defaults to 300. Protects against replayed deliveries.
        now: The current Unix time; for tests. Defaults to ``time.time()``.

    Raises:
        WebhookSignatureError: The signature is missing or wrong, the timestamp is missing,
            malformed or outside the tolerance, or the body is not a JSON event.
    """
    if not secret:
        raise WebhookSignatureError("no webhook secret was given")
    if not signature:
        raise WebhookSignatureError(f"missing {SIGNATURE_HEADER} header")
    ts_text = str(timestamp).strip()
    if not ts_text:
        raise WebhookSignatureError(f"missing {TIMESTAMP_HEADER} header")
    try:
        ts = int(ts_text)
    except ValueError:
        raise WebhookSignatureError(f"{TIMESTAMP_HEADER} is not a Unix timestamp") from None

    expected = compute_signature(raw_body, ts_text, secret)
    given = signature.strip().lower().encode("utf-8")
    if not hmac.compare_digest(expected.encode("ascii"), given):
        raise WebhookSignatureError("webhook signature does not match")

    current = time.time() if now is None else now
    if abs(current - ts) > tolerance:
        raise WebhookSignatureError("webhook timestamp is outside the tolerance")

    try:
        data = json.loads(_as_bytes(raw_body).decode("utf-8"))
        if not isinstance(data, dict):
            raise TypeError("not an object")
        return WebhookEvent.from_dict(data)
    except (ValueError, TypeError, KeyError) as exc:
        raise WebhookSignatureError("webhook body is not a valid DiOTP event") from exc


def verify_webhook_headers(
    raw_body: Union[bytes, str],
    headers: Mapping[str, str],
    secret: str,
    tolerance: int = DEFAULT_TOLERANCE,
    *,
    now: Optional[float] = None,
) -> WebhookEvent:
    """Verify a webhook using its request headers, matched case-insensitively.

    Works with a plain dict or a framework's header object (Flask, Django, Starlette).
    Raises :class:`WebhookSignatureError` like :func:`verify_webhook`.
    """
    lowered = {str(k).lower(): v for k, v in headers.items()}
    return verify_webhook(
        raw_body,
        lowered.get(SIGNATURE_HEADER.lower(), ""),
        lowered.get(TIMESTAMP_HEADER.lower(), ""),
        secret,
        tolerance,
        now=now,
    )
