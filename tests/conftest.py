from __future__ import annotations

import json
from typing import Any, Callable, Optional, Union

import httpx
import pytest

from diotp import AsyncDiOTP, DiOTP

API_KEY = "dio_testkey_abcdefghijklmnop1234"
BASE = "https://api-diotp.diorbit.com/v1"

SEND_OK = {
    "request_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
    "channel": "sms",
    "expires_at": "2026-11-16T10:05:00+00:00",
}
VERIFY_OK = {
    "request_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
    "verified": True,
    "verified_at": "2026-11-16T10:01:12+00:00",
}
ME_LIVE = {
    "client": {"id": 42, "name": "Example Store", "status": "live"},
    "key": {"id": 7, "name": "Production server", "last_four": "1234"},
}
USAGE_OK = {
    "period": "2026-11",
    "attempts": 42,
    "accepted": 40,
    "billable_units": 40,
    "amount": "16.00",
}

Reply = Union[httpx.Response, Exception]


def error_response(
    status: int, code: str, message: str = "msg", headers: Optional[dict[str, str]] = None
) -> httpx.Response:
    return httpx.Response(
        status,
        json={"error": {"code": code, "message": message, "request_id": "rid-" + code}},
        headers=headers,
    )


class Recorder:
    """A scripted HTTP transport: returns the replies in order and records each request."""

    def __init__(self, *replies: Reply) -> None:
        self.replies = list(replies)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, Exception):
            raise reply
        return reply

    def body(self, i: int = -1) -> Any:
        return json.loads(self.requests[i].content)


@pytest.fixture
def make_client() -> Callable[..., tuple[DiOTP, Recorder]]:
    def factory(*replies: Reply, **kwargs: Any) -> tuple[DiOTP, Recorder]:
        rec = Recorder(*replies)
        http = httpx.Client(transport=httpx.MockTransport(rec))
        client = DiOTP(kwargs.pop("api_key", API_KEY), http_client=http, **kwargs)
        client._sleep = lambda _s: None
        return client, rec

    return factory


@pytest.fixture
def make_async_client() -> Callable[..., tuple[AsyncDiOTP, Recorder]]:
    def factory(*replies: Reply, **kwargs: Any) -> tuple[AsyncDiOTP, Recorder]:
        rec = Recorder(*replies)
        http = httpx.AsyncClient(transport=httpx.MockTransport(rec))
        client = AsyncDiOTP(kwargs.pop("api_key", API_KEY), http_client=http, **kwargs)

        async def no_sleep(_s: float) -> None:
            return None

        client._sleep = no_sleep
        return client, rec

    return factory
