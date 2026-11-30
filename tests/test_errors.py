from __future__ import annotations

import email.utils
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from conftest import error_response
from diotp import (
    AuthenticationError,
    ConflictError,
    DiOTPError,
    ExpiredError,
    InsufficientBalanceError,
    InvalidCodeError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitError,
    ServerError,
    TrialError,
    ValidationError,
)
from diotp._client import _parse_retry_after

# Every code a customer can receive, from the OpenAPI spec and /docs/errors.
DOCUMENTED = [
    (400, "invalid_code", InvalidCodeError),
    (401, "unauthorized", AuthenticationError),
    (402, "trial_used_up", TrialError),
    (402, "insufficient_balance", InsufficientBalanceError),
    (403, "trial_restricted", TrialError),
    (403, "account_suspended", PermissionDeniedError),
    (404, "not_found", NotFoundError),
    (409, "already_verified", ConflictError),
    (409, "not_pending", ConflictError),
    (409, "idempotency_key_reused", ConflictError),
    (409, "channel_not_enabled", ConflictError),
    (410, "expired", ExpiredError),
    (422, "invalid_request", ValidationError),
    (422, "template_not_available", ValidationError),
    (429, "resend_cooldown", RateLimitError),
    (429, "phone_hourly_limit", RateLimitError),
    (429, "phone_daily_limit", RateLimitError),
    (429, "api_key_minute_limit", RateLimitError),
    (429, "rate_limited", RateLimitError),
    (429, "too_many_attempts", RateLimitError),
    (429, "test_limit", TrialError),
    (503, "sending_unavailable", ServerError),
]


@pytest.mark.parametrize(("status", "code", "cls"), DOCUMENTED)
def test_documented_codes_map(make_client, status: int, code: str, cls: type) -> None:
    client, _ = make_client(error_response(status, code, "the message"), max_retries=0)
    with pytest.raises(cls) as info:
        client.send_otp("9876543210")
    err = info.value
    assert type(err) is cls
    assert isinstance(err, DiOTPError)
    assert err.code == code
    assert err.status == status
    assert err.message == "the message"
    assert err.request_id == "rid-" + code
    assert code in str(err)
    assert "rid-" + code in str(err)


def test_invalid_code_is_a_validation_error() -> None:
    assert issubclass(InvalidCodeError, ValidationError)


@pytest.mark.parametrize(
    ("status", "cls"),
    [
        (400, ValidationError),
        (401, AuthenticationError),
        (402, InsufficientBalanceError),
        (403, PermissionDeniedError),
        (404, NotFoundError),
        (409, ConflictError),
        (410, ExpiredError),
        (422, ValidationError),
        (429, RateLimitError),
        (500, ServerError),
        (502, ServerError),
        (418, DiOTPError),
    ],
)
def test_unknown_codes_map_by_status(make_client, status: int, cls: type) -> None:
    client, _ = make_client(error_response(status, "brand_new_code"), max_retries=0)
    with pytest.raises(cls) as info:
        client.me()
    assert type(info.value) is cls
    assert info.value.code == "brand_new_code"


def test_non_json_error_body(make_client) -> None:
    client, _ = make_client(
        httpx.Response(502, text="<html>Bad Gateway</html>", headers={"X-Request-Id": "hdr-rid"}),
        max_retries=0,
    )
    with pytest.raises(ServerError) as info:
        client.me()
    assert info.value.code == "http_502"
    assert info.value.status == 502
    assert info.value.request_id == "hdr-rid"
    assert "502" in info.value.message


def test_request_id_falls_back_to_header(make_client) -> None:
    resp = httpx.Response(
        401,
        json={"error": {"code": "unauthorized", "message": "invalid api key"}},
        headers={"X-Request-Id": "from-header"},
    )
    client, _ = make_client(resp)
    with pytest.raises(AuthenticationError) as info:
        client.me()
    assert info.value.request_id == "from-header"


def test_retry_after_absent_is_none(make_client) -> None:
    client, _ = make_client(error_response(429, "rate_limited"))
    with pytest.raises(RateLimitError) as info:
        client.send_otp("9876543210")
    assert info.value.retry_after is None


def test_retry_after_seconds(make_client) -> None:
    client, _ = make_client(error_response(429, "rate_limited", headers={"Retry-After": "12"}))
    with pytest.raises(RateLimitError) as info:
        client.send_otp("9876543210")
    assert info.value.retry_after == 12


def test_retry_after_http_date() -> None:
    when = datetime.now(timezone.utc) + timedelta(seconds=30)
    value = _parse_retry_after(email.utils.format_datetime(when, usegmt=True))
    assert value is not None
    assert 25 <= value <= 31
    past = datetime.now(timezone.utc) - timedelta(seconds=30)
    assert _parse_retry_after(email.utils.format_datetime(past, usegmt=True)) == 0


def test_retry_after_naive_date() -> None:
    assert _parse_retry_after("Wed, 21 Oct 2015 07:28:00 -0000") == 0


def test_retry_after_garbage() -> None:
    assert _parse_retry_after("soon") is None
    assert _parse_retry_after("  ") is None
    assert _parse_retry_after(None) is None


def test_error_repr_and_str() -> None:
    err = DiOTPError("plain")
    assert str(err) == "plain"
    assert "DiOTPError(message='plain'" in repr(err)
    err2 = DiOTPError("x", code="c", status=409, request_id="r")
    assert str(err2) == "409 c: x (request_id=r)"
