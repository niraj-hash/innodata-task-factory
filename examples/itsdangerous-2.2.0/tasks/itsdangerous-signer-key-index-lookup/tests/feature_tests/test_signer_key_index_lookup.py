import hashlib
import pickle
from functools import partial

import pytest
from freezegun import freeze_time

from itsdangerous.exc import BadSignature
from itsdangerous.serializer import Serializer
from itsdangerous.signer import Signer
from itsdangerous.timed import TimestampSigner
from itsdangerous.url_safe import URLSafeTimedSerializer
from test_itsdangerous.test_serializer import coerce_str


class TestSignerGetKeyIndex:
    def test_old_key_returns_zero(self):
        signed = Signer("a").sign("value")
        assert Signer(["a", "b"]).get_key_index(signed) == 0

    def test_newest_key_returns_last_index(self):
        signer = Signer(["a", "b", "c"])
        assert signer.get_key_index(signer.sign("value")) == 2

    def test_middle_key(self):
        signed = Signer("b").sign("value")
        assert Signer(["a", "b", "c"]).get_key_index(signed) == 1

    def test_str_signed_value(self):
        signed = Signer("a").sign("value").decode()
        assert Signer(["a", "b"]).get_key_index(signed) == 0

    def test_duplicate_keys_newest_first(self):
        signed = Signer("a").sign("value")
        assert Signer(["a", "b", "a"]).get_key_index(signed) == 2

    def test_bad_signature(self):
        signed = Signer("a").sign("value")

        with pytest.raises(BadSignature) as exc_info:
            Signer(["a", "b"]).get_key_index(signed[:-1])

        assert "does not match" in str(exc_info.value)
        assert exc_info.value.payload == b"value"

    def test_unknown_key(self):
        signed = Signer("x").sign("value")

        with pytest.raises(BadSignature, match="does not match"):
            Signer(["a", "b"]).get_key_index(signed)

    def test_missing_separator(self):
        with pytest.raises(BadSignature) as exc_info:
            Signer(["a", "b"]).get_key_index(b"value")

        message = str(exc_info.value)
        assert "No" in message
        assert "found in value" in message

    def test_timestamp_signer_ignores_age(self):
        with freeze_time("2020-01-01"):
            signed = TimestampSigner("a").sign("value")

        signer = TimestampSigner(["a", "b"])

        with freeze_time("2100-01-01"):
            assert signer.get_key_index(signed) == 0


class TestSerializerGetKeyIndex:
    @pytest.fixture(params=(Serializer, partial(Serializer, serializer=pickle)))
    def serializer_factory(self, request):
        return partial(request.param, secret_key=["a", "b", "c"])

    @pytest.fixture()
    def serializer(self, serializer_factory):
        return serializer_factory()

    @pytest.fixture()
    def value(self):
        return {"id": 42}

    def test_dumps_returns_newest_index(self, serializer, value):
        token = serializer.dumps(value)
        assert serializer.get_key_index(token) == len(serializer.secret_keys) - 1

    def test_old_key_token(self, serializer_factory, value):
        token = serializer_factory(secret_key="a").dumps(value)
        assert serializer_factory().get_key_index(token) == 0

    def test_accepts_str_and_bytes(self, value):
        serializer = Serializer(["a", "b", "c"])
        token = serializer.dumps(value)
        assert isinstance(token, str)
        assert serializer.get_key_index(token) == 2
        assert serializer.get_key_index(token.encode()) == 2

    def test_tampered_token(self, serializer, value):
        token = serializer.dumps(value)

        with pytest.raises(BadSignature) as exc_info:
            serializer.get_key_index(token[:-1])

        assert serializer.load_payload(exc_info.value.payload) == value

    def test_different_salt(self, serializer, value):
        token = serializer.dumps(value, salt="other")
        assert serializer.get_key_index(token, salt="other") == 2

        with pytest.raises(BadSignature):
            serializer.get_key_index(token)

    def test_missing_separator(self, serializer, value):
        no_sep = coerce_str(serializer.dumps(value), "value")

        with pytest.raises(BadSignature, match="found in value"):
            serializer.get_key_index(no_sep)

    def test_fallback_signers_not_tried(self, serializer_factory, value):
        old = serializer_factory(signer_kwargs={"digest_method": hashlib.sha512})
        token = old.dumps(value)
        serializer = serializer_factory(
            fallback_signers=[{"digest_method": hashlib.sha512}]
        )
        assert serializer.loads(token) == value

        with pytest.raises(BadSignature):
            serializer.get_key_index(token)


def test_url_safe_timed_serializer():
    with freeze_time("2020-01-01"):
        token = URLSafeTimedSerializer("a").dumps({"id": 42})

    serializer = URLSafeTimedSerializer(["a", "b"])

    with freeze_time("2100-01-01"):
        assert serializer.get_key_index(token) == 0
        assert serializer.get_key_index(serializer.dumps({"id": 42})) == 1
