from __future__ import annotations

import uuid

import httpx
import pytest

from conftest import API_KEY, ME_LIVE, SEND_OK, USAGE_OK, VERIFY_OK, error_response
from diotp import (
    AsyncDiOTP,
    ConfigurationError,
    InvalidCodeError,
    NetworkError,
    RateLimitError,
    ServerError,
    TrialError,
)


async def test_send_and_verify(make_async_client) -> None:
    client, rec = make_async_client(
        httpx.Response(200, json=SEND_OK), httpx.Response(200, json=VERIFY_OK)
    )
    async with client:
        otp = await client.send_otp("9876543210", template="t1")
        result = await client.verify_otp(otp.request_id, "482913")
    assert result.verified
    assert uuid.UUID(rec.requests[0].headers["Idempotency-Key"]).version == 4
    assert rec.body(0)["template"] == "t1"
    assert rec.requests[0].headers["User-Agent"] == "diotp-python/1.0.0"


async def test_resend_new_key(make_async_client) -> None:
    client, _ = make_async_client(httpx.Response(200, json=SEND_OK))
    a = await client.send_otp("9876543210", idempotency_key="k1")
    b = await client.resend_otp("9876543210")
    assert a.idempotency_key == "k1"
    assert b.idempotency_key not in (None, "k1")


async def test_me_usage_test_mode(make_async_client) -> None:
    trial = {**ME_LIVE, "client": {**ME_LIVE["client"], "status": "trial"}}
    client, rec = make_async_client(
        httpx.Response(200, json=ME_LIVE),
        httpx.Response(200, json=USAGE_OK),
        httpx.Response(200, json=trial),
        httpx.Response(200, json=ME_LIVE),
    )
    assert (await client.me()).client.name == "Example Store"
    assert (await client.usage("2026-11")).amount == "16.00"
    assert rec.requests[1].url.params["period"] == "2026-11"
    assert await client.is_test_mode() is True
    assert await client.is_test_mode() is False


async def test_retry_reuses_key(make_async_client) -> None:
    client, rec = make_async_client(
        httpx.ConnectError("x"), httpx.Response(503, text=""), httpx.Response(200, json=SEND_OK)
    )
    await client.send_otp("9876543210")
    assert len(rec.requests) == 3
    assert len({r.headers["Idempotency-Key"] for r in rec.requests}) == 1


async def test_network_error_exhausted(make_async_client) -> None:
    client, rec = make_async_client(httpx.ConnectTimeout("x"), max_retries=1)
    with pytest.raises(NetworkError):
        await client.me()
    assert len(rec.requests) == 2


async def test_server_error_exhausted(make_async_client) -> None:
    client, rec = make_async_client(httpx.Response(500, text=""))
    with pytest.raises(ServerError):
        await client.me()
    assert len(rec.requests) == 3


async def test_verify_narrow_retry(make_async_client) -> None:
    client, rec = make_async_client(httpx.Response(500, text=""))
    with pytest.raises(ServerError):
        await client.verify_otp("r", "1234")
    assert len(rec.requests) == 1

    client2, rec2 = make_async_client(
        httpx.Response(504, text=""), httpx.Response(200, json=VERIFY_OK)
    )
    assert (await client2.verify_otp("r", "1234")).verified
    assert len(rec2.requests) == 2


async def test_errors_map(make_async_client) -> None:
    client, rec = make_async_client(
        error_response(400, "invalid_code"),
        error_response(403, "trial_restricted"),
        error_response(429, "phone_hourly_limit"),
    )
    with pytest.raises(InvalidCodeError):
        await client.verify_otp("r", "0000")
    with pytest.raises(TrialError):
        await client.send_otp("1234567")
    with pytest.raises(RateLimitError):
        await client.send_otp("1234567")
    assert len(rec.requests) == 3


async def test_owned_client_closed() -> None:
    async with AsyncDiOTP(API_KEY) as client:
        inner = client._client
    assert inner.is_closed


async def test_passed_client_kept_open() -> None:
    http = httpx.AsyncClient()
    client = AsyncDiOTP(API_KEY, http_client=http)
    await client.aclose()
    assert not http.is_closed
    await http.aclose()


async def test_default_sleep_used(make_async_client) -> None:
    client, _ = make_async_client(httpx.ConnectError("x"), httpx.Response(200, json=ME_LIVE))
    slept: list[float] = []

    async def record(s: float) -> None:
        slept.append(s)

    client._sleep = record
    await client.me()
    assert len(slept) == 1


def test_async_missing_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DIOTP_API_KEY", raising=False)
    with pytest.raises(ConfigurationError):
        AsyncDiOTP()


def test_async_repr_masks_key() -> None:
    client = AsyncDiOTP(API_KEY)
    assert API_KEY not in repr(client)
    assert "AsyncDiOTP(api_key='dio_...1234'" in repr(client)
