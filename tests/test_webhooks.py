from __future__ import annotations

import dataclasses
import hashlib
import hmac
import json
import time
from datetime import timezone

import pytest

from diotp import (
    WebhookEvent,
    WebhookSignatureError,
    compute_signature,
    verify_webhook,
    verify_webhook_headers,
)

SECRET = "whsec_test_secret_value"
NOW = 1_800_000_000


def make_body(**extra: object) -> str:
    payload = {
        "event": "otp.delivered",
        "created_at": "2027-01-15T08:00:00.123456+00:00",
        "request_id": "req_1",
        "channel": "sms",
        "status": "delivered",
        **extra,
    }
    return json.dumps(payload)


def server_sign(secret: str, timestamp: str, body: str) -> str:
    # The gateway's own signing function, copied from services/webhooks.py.
    return hmac.new(secret.encode(), f"{timestamp}.{body}".encode(), hashlib.sha256).hexdigest()


def test_compute_signature_matches_gateway() -> None:
    body = make_body()
    assert compute_signature(body, NOW, SECRET) == server_sign(SECRET, str(NOW), body)
    assert compute_signature(body.encode(), str(NOW), SECRET) == server_sign(SECRET, str(NOW), body)


def test_valid_str_body() -> None:
    body = make_body()
    sig = server_sign(SECRET, str(NOW), body)
    event = verify_webhook(body, sig, str(NOW), SECRET, now=NOW + 10)
    assert isinstance(event, WebhookEvent)
    assert event.event == "otp.delivered"
    assert event.request_id == "req_1"
    assert event.channel == "sms"
    assert event.status == "delivered"
    assert event.created_at.tzinfo == timezone.utc
    assert event.raw["event"] == "otp.delivered"


def test_valid_bytes_body_int_timestamp() -> None:
    body = make_body().encode()
    sig = server_sign(SECRET, str(NOW), body.decode())
    event = verify_webhook(body, sig.upper(), NOW, SECRET, now=NOW)
    assert event.event == "otp.delivered"


def test_verified_event_without_optional_fields() -> None:
    body = json.dumps(
        {"event": "otp.verified", "created_at": "2027-01-15T08:00:00Z", "request_id": "req_2"}
    )
    sig = server_sign(SECRET, str(NOW), body)
    event = verify_webhook(body, sig, NOW, SECRET, now=NOW)
    assert event.event == "otp.verified"
    assert event.channel is None
    assert event.status is None


def test_event_is_frozen() -> None:
    body = make_body()
    event = verify_webhook(body, server_sign(SECRET, str(NOW), body), NOW, SECRET, now=NOW)
    with pytest.raises(dataclasses.FrozenInstanceError):
        event.event = "x"  # type: ignore[misc]


def test_default_now_uses_clock() -> None:
    ts = str(int(time.time()))
    body = make_body()
    assert verify_webhook(body, server_sign(SECRET, ts, body), ts, SECRET).event == "otp.delivered"


def test_wrong_secret() -> None:
    body = make_body()
    sig = server_sign("whsec_other", str(NOW), body)
    with pytest.raises(WebhookSignatureError, match="does not match"):
        verify_webhook(body, sig, NOW, SECRET, now=NOW)


def test_tampered_body() -> None:
    body = make_body()
    sig = server_sign(SECRET, str(NOW), body)
    with pytest.raises(WebhookSignatureError):
        verify_webhook(make_body(status="failed"), sig, NOW, SECRET, now=NOW)


def test_tampered_timestamp() -> None:
    body = make_body()
    sig = server_sign(SECRET, str(NOW), body)
    with pytest.raises(WebhookSignatureError):
        verify_webhook(body, sig, NOW + 1, SECRET, now=NOW)


def test_non_ascii_signature_rejected() -> None:
    with pytest.raises(WebhookSignatureError):
        verify_webhook(make_body(), "é" * 64, NOW, SECRET, now=NOW)


@pytest.mark.parametrize("offset", [301, -301, 10_000])
def test_stale_timestamp(offset: int) -> None:
    body = make_body()
    sig = server_sign(SECRET, str(NOW), body)
    with pytest.raises(WebhookSignatureError, match="tolerance"):
        verify_webhook(body, sig, NOW, SECRET, now=NOW + offset)


def test_custom_tolerance() -> None:
    body = make_body()
    sig = server_sign(SECRET, str(NOW), body)
    assert verify_webhook(body, sig, NOW, SECRET, tolerance=1000, now=NOW + 900)
    with pytest.raises(WebhookSignatureError):
        verify_webhook(body, sig, NOW, SECRET, tolerance=10, now=NOW + 11)


@pytest.mark.parametrize(
    ("signature", "timestamp", "secret", "match"),
    [
        ("", NOW, SECRET, "missing X-Diorbit-Signature"),
        ("abc", "", SECRET, "missing X-Diorbit-Timestamp"),
        ("abc", "not-a-number", SECRET, "not a Unix timestamp"),
        ("abc", NOW, "", "no webhook secret"),
    ],
)
def test_missing_or_malformed(signature: str, timestamp: object, secret: str, match: str) -> None:
    with pytest.raises(WebhookSignatureError, match=match):
        verify_webhook(make_body(), signature, timestamp, secret, now=NOW)  # type: ignore[arg-type]


@pytest.mark.parametrize("body", ["not json", "[1, 2]", json.dumps({"event": "otp.sent"})])
def test_invalid_payload(body: str) -> None:
    sig = server_sign(SECRET, str(NOW), body)
    with pytest.raises(WebhookSignatureError, match="not a valid DiOTP event"):
        verify_webhook(body, sig, NOW, SECRET, now=NOW)


def test_headers_variant_case_insensitive() -> None:
    body = make_body()
    sig = server_sign(SECRET, str(NOW), body)
    headers = {"x-diorbit-signature": sig, "X-DIORBIT-TIMESTAMP": str(NOW), "x-diorbit-event": "e"}
    event = verify_webhook_headers(body.encode(), headers, SECRET, now=NOW)
    assert event.event == "otp.delivered"


def test_headers_variant_missing() -> None:
    with pytest.raises(WebhookSignatureError, match="missing"):
        verify_webhook_headers(make_body(), {}, SECRET, now=NOW)
