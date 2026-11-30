from __future__ import annotations

import dataclasses

import pytest

import diotp
from conftest import ME_LIVE, SEND_OK, USAGE_OK
from diotp import Account, SendResult, Usage


def test_models_are_frozen() -> None:
    result = SendResult.from_dict(SEND_OK)
    with pytest.raises(dataclasses.FrozenInstanceError):
        result.request_id = "x"  # type: ignore[misc]


def test_models_hashable_and_equal_ignoring_raw() -> None:
    a = Usage.from_dict(USAGE_OK)
    b = Usage.from_dict({**USAGE_OK, "extra": 1})
    assert a == b
    assert hash(a) == hash(b)
    assert b.raw["extra"] == 1


def test_unknown_fields_kept_in_raw() -> None:
    account = Account.from_dict({**ME_LIVE, "future": True})
    assert account.raw["future"] is True
    assert "raw" not in repr(account)


def test_z_suffix_parsed() -> None:
    result = SendResult.from_dict({**SEND_OK, "expires_at": "2026-11-16T10:05:00Z"})
    assert result.expires_at.utcoffset() is not None


def test_all_exports_resolve() -> None:
    for name in diotp.__all__:
        assert hasattr(diotp, name), name
