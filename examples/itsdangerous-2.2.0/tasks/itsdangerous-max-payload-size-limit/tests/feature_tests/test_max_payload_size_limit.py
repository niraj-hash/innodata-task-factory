import pickle
import tracemalloc
import zlib
from functools import partial
from typing import Any

import pytest

import itsdangerous
from itsdangerous.encoding import base64_encode
from itsdangerous.exc import BadPayload
from itsdangerous.exc import BadSignature


@pytest.fixture(
    params=(
        itsdangerous.Serializer,
        partial(itsdangerous.Serializer, serializer=pickle),
    ),
    ids=("json", "pickle"),
)
def serializer_factory(request):
    return partial(request.param, secret_key="secret_key")


@pytest.fixture(
    params=(itsdangerous.URLSafeSerializer, itsdangerous.URLSafeTimedSerializer)
)
def url_safe_factory(request):
    return partial(request.param, secret_key="secret_key")


@pytest.fixture()
def value():
    return {"id": 42, "name": "x" * 50}


def test_default_is_no_limit(serializer_factory):
    assert itsdangerous.Serializer.default_max_payload_size is None
    serializer = serializer_factory()
    assert serializer.max_payload_size is None
    big = "x" * 100_000
    assert serializer.loads(serializer.dumps(big)) == big


def test_under_limit_round_trips(serializer_factory, value: Any):
    serializer = serializer_factory(max_payload_size=1000)
    assert serializer.max_payload_size == 1000
    assert serializer.loads(serializer.dumps(value)) == value


def test_over_limit_raises_bad_payload(serializer_factory, value: Any):
    serializer = serializer_factory(max_payload_size=10)
    signed = serializer.dumps(value)

    with pytest.raises(BadPayload, match="exceeds the maximum size") as exc_info:
        serializer.loads(signed)

    assert exc_info.value.original_error is None


def test_exact_limit_is_accepted(serializer_factory, value: Any):
    size = len(serializer_factory().dump_payload(value))
    serializer = serializer_factory(max_payload_size=size)
    assert serializer.loads(serializer.dumps(value)) == value

    smaller = serializer_factory(max_payload_size=size - 1)

    with pytest.raises(BadPayload, match="exceeds the maximum size"):
        smaller.loads(serializer.dumps(value))


def test_data_serializer_loads_not_called():
    calls = []

    class Recording:
        @staticmethod
        def dumps(obj: Any) -> str:
            return "x" * 100

        @staticmethod
        def loads(payload: str) -> Any:
            calls.append(payload)
            return payload

    serializer = itsdangerous.Serializer(
        "secret_key", serializer=Recording, max_payload_size=50
    )
    signed = serializer.dumps(None)

    with pytest.raises(BadPayload, match="exceeds the maximum size"):
        serializer.loads(signed)

    assert calls == []


@pytest.mark.parametrize("size", (0, -1))
def test_non_positive_limit_raises_value_error(size: int):
    with pytest.raises(ValueError, match="max_payload_size"):
        itsdangerous.Serializer("secret_key", max_payload_size=size)


def test_subclass_default_applies():
    class Limited(itsdangerous.Serializer):
        default_max_payload_size = 10

    serializer = Limited("secret_key")
    assert serializer.max_payload_size == 10

    with pytest.raises(BadPayload, match="exceeds the maximum size"):
        serializer.loads(serializer.dumps("x" * 20))

    assert Limited("secret_key", max_payload_size=100).max_payload_size == 100


def test_dumps_unaffected(serializer_factory, value: Any):
    limited = serializer_factory(max_payload_size=1)
    unlimited = serializer_factory()
    assert limited.dumps(value) == unlimited.dumps(value)


def test_tampered_oversized_raises_bad_signature(serializer_factory, value: Any):
    serializer = serializer_factory(max_payload_size=10)
    tampered = serializer.dumps(value)[:-1]

    with pytest.raises(BadSignature):
        serializer.loads(tampered)


def test_loads_unsafe_oversized_valid_signature(serializer_factory, value: Any):
    serializer = serializer_factory(max_payload_size=10)
    assert serializer.loads_unsafe(serializer.dumps(value)) == (False, None)


def test_loads_unsafe_oversized_bad_signature(serializer_factory, value: Any):
    serializer = serializer_factory(max_payload_size=10)
    assert serializer.loads_unsafe(serializer.dumps(value)[:-1]) == (False, None)


def test_url_safe_limit_applies_to_decompressed(url_safe_factory):
    value = "a" * 1000
    # The compressed token is far smaller than the decompressed payload.
    signed = url_safe_factory().dumps(value)
    assert signed.startswith(".")
    assert len(signed) < 100

    serializer = url_safe_factory(max_payload_size=100)

    with pytest.raises(BadPayload, match="exceeds the maximum size"):
        serializer.loads(signed)


def test_url_safe_exact_limit_compressed(url_safe_factory):
    value = "a" * 1000
    # JSON adds the two quote characters.
    serializer = url_safe_factory(max_payload_size=1002)
    signed = serializer.dumps(value)
    assert signed.startswith(".")
    assert serializer.loads(signed) == value


def test_url_safe_zlib_bomb_not_inflated(url_safe_factory):
    serializer = url_safe_factory(max_payload_size=1000)
    bomb = zlib.compress(b"0" * 10_000_000, 9)
    signed = serializer.make_signer().sign(b"." + base64_encode(bomb))

    tracemalloc.start()

    try:
        with pytest.raises(BadPayload, match="exceeds the maximum size"):
            serializer.loads(signed)

        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    assert peak < 1_000_000


def test_url_safe_truncated_stream_still_bad_payload(url_safe_factory):
    serializer = url_safe_factory(max_payload_size=1000)
    truncated = zlib.compress(b'"' + b"a" * 500 + b'"')[:-4]
    signed = serializer.make_signer().sign(b"." + base64_encode(truncated))

    with pytest.raises(BadPayload) as exc_info:
        serializer.loads(signed)

    assert isinstance(exc_info.value.original_error, zlib.error)
