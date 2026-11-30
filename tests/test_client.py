from __future__ import annotations

import uuid
from datetime import datetime, timezone
from importlib.metadata import version

import httpx
import pytest

import diotp
from conftest import API_KEY, ME_LIVE, SEND_OK, USAGE_OK, VERIFY_OK, error_response
from diotp import (
    Account,
    ConfigurationError,
    DiOTP,
    DiOTPError,
    NetworkError,
    RateLimitError,
    SendResult,
    ServerError,
    Usage,
    ValidationError,
    VerifyResult,
)
from diotp._client import _BaseClient


def test_version_matches_package_metadata() -> None:
    assert diotp.__version__ == "1.0.0"
    assert version("diotp") == diotp.__version__


# --- configuration -------------------------------------------------------------------------------


def test_missing_key_raises_configuration_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DIOTP_API_KEY", raising=False)
    with pytest.raises(ConfigurationError, match="DIOTP_API_KEY"):
        DiOTP()


def test_empty_key_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DIOTP_API_KEY", "")
    with pytest.raises(ConfigurationError):
        DiOTP()


def test_key_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DIOTP_API_KEY", "dio_fromenv_zzzz9999")
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=ME_LIVE)

    with DiOTP(http_client=httpx.Client(transport=httpx.MockTransport(handler))) as client:
        client.me()
    assert seen[0].headers["Authorization"] == "Bearer dio_fromenv_zzzz9999"


def test_argument_wins_over_env(monkeypatch: pytest.MonkeyPatch, make_client) -> None:
    monkeypatch.setenv("DIOTP_API_KEY", "dio_fromenv_zzzz9999")
    client, rec = make_client(httpx.Response(200, json=ME_LIVE))
    client.me()
    assert rec.requests[0].headers["Authorization"] == f"Bearer {API_KEY}"


def test_negative_max_retries_rejected() -> None:
    with pytest.raises(ConfigurationError):
        DiOTP(API_KEY, max_retries=-1)


def test_repr_masks_key() -> None:
    client = DiOTP(API_KEY)
    text = repr(client)
    assert API_KEY not in text
    assert "dio_...1234" in text
    assert str(client) == text
    client.close()


def test_repr_masks_short_key() -> None:
    client = DiOTP("short")
    assert "short" not in repr(client)
    assert "dio_...****" in repr(client)
    client.close()


def test_key_not_in_error_messages(make_client) -> None:
    client, _ = make_client(error_response(401, "unauthorized", "invalid api key"))
    with pytest.raises(DiOTPError) as info:
        client.me()
    assert API_KEY not in str(info.value)
    assert API_KEY not in repr(info.value)


def test_headers_and_base_url(make_client) -> None:
    client, rec = make_client(
        httpx.Response(200, json=ME_LIVE), base_url="https://example.test/v1/"
    )
    client.me()
    req = rec.requests[0]
    assert str(req.url) == "https://example.test/v1/me"
    assert req.headers["User-Agent"] == "diotp-python/1.0.0"
    assert req.headers["Accept"] == "application/json"
    assert req.headers["Authorization"] == f"Bearer {API_KEY}"


def test_owned_client_closed_by_context_manager() -> None:
    with DiOTP(API_KEY) as client:
        inner = client._client
    assert inner.is_closed


def test_passed_client_not_closed() -> None:
    http = httpx.Client()
    with DiOTP(API_KEY, http_client=http):
        pass
    assert not http.is_closed
    http.close()


# --- methods -------------------------------------------------------------------------------------


def test_send_otp(make_client) -> None:
    client, rec = make_client(httpx.Response(200, json=SEND_OK))
    result = client.send_otp("9876543210", purpose="signup")
    assert isinstance(result, SendResult)
    assert result.request_id == SEND_OK["request_id"]
    assert result.channel == "sms"
    assert result.expires_at == datetime(2026, 11, 16, 10, 5, tzinfo=timezone.utc)
    req = rec.requests[0]
    assert req.method == "POST"
    assert req.url.path == "/v1/otp/send"
    assert req.headers["Content-Type"] == "application/json"
    assert rec.body() == {
        "to": "9876543210",
        "country_code": 91,
        "channel": "sms",
        "purpose": "signup",
    }
    key = req.headers["Idempotency-Key"]
    assert uuid.UUID(key).version == 4
    assert result.idempotency_key == key


def test_send_otp_all_options(make_client) -> None:
    client, rec = make_client(httpx.Response(200, json={**SEND_OK, "channel": "whatsapp"}))
    result = client.send_otp(
        "447700900123",
        country_code=44,
        channel="whatsapp",
        purpose="payment",
        template="tpl_1",
        idempotency_key="my-key",
    )
    assert result.channel == "whatsapp"
    assert rec.body() == {
        "to": "447700900123",
        "country_code": 44,
        "channel": "whatsapp",
        "purpose": "payment",
        "template": "tpl_1",
    }
    assert rec.requests[0].headers["Idempotency-Key"] == "my-key"


def test_each_send_gets_a_new_key(make_client) -> None:
    client, rec = make_client(httpx.Response(200, json=SEND_OK))
    client.send_otp("9876543210")
    client.send_otp("9876543210")
    keys = {r.headers["Idempotency-Key"] for r in rec.requests}
    assert len(keys) == 2


def test_resend_uses_new_key(make_client) -> None:
    client, rec = make_client(httpx.Response(200, json=SEND_OK))
    first = client.send_otp("9876543210", idempotency_key="fixed")
    second = client.resend_otp("9876543210", channel="sms", purpose="login", template="t")
    assert rec.requests[1].url.path == "/v1/otp/send"
    assert second.idempotency_key != first.idempotency_key
    assert rec.requests[1].headers["Idempotency-Key"] != "fixed"
    assert rec.body()["template"] == "t"


def test_resend_cooldown_raises_rate_limit(make_client) -> None:
    client, rec = make_client(error_response(429, "resend_cooldown"))
    with pytest.raises(RateLimitError) as info:
        client.resend_otp("9876543210")
    assert info.value.code == "resend_cooldown"
    assert len(rec.requests) == 1


def test_verify_otp(make_client) -> None:
    client, rec = make_client(httpx.Response(200, json=VERIFY_OK))
    result = client.verify_otp(VERIFY_OK["request_id"], "482913")
    assert isinstance(result, VerifyResult)
    assert result.verified is True
    assert result.verified_at.tzinfo is not None
    assert rec.requests[0].url.path == "/v1/otp/verify"
    assert rec.body() == {"request_id": VERIFY_OK["request_id"], "code": "482913"}
    assert "Idempotency-Key" not in rec.requests[0].headers


def test_me(make_client) -> None:
    client, rec = make_client(httpx.Response(200, json=ME_LIVE))
    account = client.me()
    assert isinstance(account, Account)
    assert account.client.id == 42
    assert account.client.status == "live"
    assert account.key.last_four == "1234"
    assert rec.requests[0].method == "GET"
    assert rec.requests[0].url.path == "/v1/me"


def test_usage_default_period(make_client) -> None:
    client, rec = make_client(httpx.Response(200, json=USAGE_OK))
    usage = client.usage()
    assert isinstance(usage, Usage)
    assert usage.amount == "16.00"
    assert isinstance(usage.amount, str)
    assert usage.billable_units == 40
    assert rec.requests[0].url.query == b""


def test_usage_with_period(make_client) -> None:
    client, rec = make_client(httpx.Response(200, json=USAGE_OK))
    client.usage("2026-10")
    assert rec.requests[0].url.params["period"] == "2026-10"


def test_usage_bad_period(make_client) -> None:
    client, _ = make_client(error_response(422, "invalid_request", "period must be YYYY-MM"))
    with pytest.raises(ValidationError, match="period must be YYYY-MM"):
        client.usage("bad")


@pytest.mark.parametrize(
    ("status", "expected"),
    [("trial", True), ("pending_review", True), ("live", False), ("suspended", False)],
)
def test_is_test_mode(make_client, status: str, expected: bool) -> None:
    body = {**ME_LIVE, "client": {**ME_LIVE["client"], "status": status}}
    client, _ = make_client(httpx.Response(200, json=body))
    assert client.is_test_mode() is expected


def test_non_json_success_raises(make_client) -> None:
    client, _ = make_client(httpx.Response(200, text="<html>"))
    with pytest.raises(DiOTPError) as info:
        client.me()
    assert info.value.code == "invalid_response"


# --- retries -------------------------------------------------------------------------------------


def test_retry_on_network_error_then_success(make_client) -> None:
    client, rec = make_client(
        httpx.ConnectError("boom"), httpx.ReadTimeout("slow"), httpx.Response(200, json=SEND_OK)
    )
    result = client.send_otp("9876543210")
    assert result.request_id == SEND_OK["request_id"]
    assert len(rec.requests) == 3
    keys = {r.headers["Idempotency-Key"] for r in rec.requests}
    assert len(keys) == 1


def test_network_error_after_retries(make_client) -> None:
    client, rec = make_client(httpx.ConnectError("boom"))
    with pytest.raises(NetworkError) as info:
        client.me()
    assert len(rec.requests) == 3
    assert info.value.status is None
    assert isinstance(info.value.__cause__, httpx.ConnectError)


def test_timeout_message(make_client) -> None:
    client, _ = make_client(httpx.ReadTimeout("slow"), max_retries=0)
    with pytest.raises(NetworkError, match="timed out"):
        client.me()


def test_retry_on_5xx_reuses_idempotency_key(make_client) -> None:
    client, rec = make_client(
        error_response(503, "sending_unavailable"),
        httpx.Response(500, text="oops"),
        httpx.Response(200, json=SEND_OK),
    )
    client.send_otp("9876543210", idempotency_key="abc")
    assert len(rec.requests) == 3
    assert all(r.headers["Idempotency-Key"] == "abc" for r in rec.requests)


def test_5xx_after_retries_raises_server_error(make_client) -> None:
    client, rec = make_client(error_response(503, "sending_unavailable"), max_retries=1)
    with pytest.raises(ServerError) as info:
        client.send_otp("9876543210")
    assert info.value.code == "sending_unavailable"
    assert len(rec.requests) == 2


def test_max_retries_zero_disables(make_client) -> None:
    client, rec = make_client(error_response(503, "sending_unavailable"), max_retries=0)
    with pytest.raises(ServerError):
        client.me()
    assert len(rec.requests) == 1


@pytest.mark.parametrize("status", [400, 401, 402, 403, 404, 409, 410, 422, 429])
def test_no_retry_on_4xx(make_client, status: int) -> None:
    client, rec = make_client(error_response(status, "whatever"))
    with pytest.raises(DiOTPError):
        client.send_otp("9876543210")
    assert len(rec.requests) == 1


def test_verify_not_retried_on_500(make_client) -> None:
    client, rec = make_client(httpx.Response(500, text="oops"))
    with pytest.raises(ServerError):
        client.verify_otp("r", "1234")
    assert len(rec.requests) == 1


@pytest.mark.parametrize("status", [502, 503, 504])
def test_verify_retried_on_gateway_errors(make_client, status: int) -> None:
    client, rec = make_client(
        httpx.Response(status, text="bad gateway"), httpx.Response(200, json=VERIFY_OK)
    )
    assert client.verify_otp("r", "1234").verified
    assert len(rec.requests) == 2


def test_verify_retried_on_network_error(make_client) -> None:
    client, rec = make_client(httpx.ConnectError("boom"), httpx.Response(200, json=VERIFY_OK))
    assert client.verify_otp("r", "1234").verified
    assert len(rec.requests) == 2


def test_backoff_full_jitter_bounds() -> None:
    for attempt, cap in [(0, 0.5), (1, 1.0), (2, 2.0), (3, 4.0), (4, 8.0), (10, 8.0)]:
        for _ in range(50):
            assert 0 <= _BaseClient._backoff(attempt) <= cap


def test_backoff_sleep_called(make_client) -> None:
    client, _ = make_client(httpx.ConnectError("boom"), httpx.Response(200, json=ME_LIVE))
    slept: list[float] = []
    client._sleep = slept.append
    client.me()
    assert len(slept) == 1
    assert 0 <= slept[0] <= 0.5
