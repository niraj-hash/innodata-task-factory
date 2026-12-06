import hashlib
import pickle
from datetime import timedelta
from functools import partial
from io import BytesIO
from io import StringIO
from typing import cast
from typing import IO

import pytest
from freezegun import freeze_time

import itsdangerous


def make_sha256_serializer_class(base=None, **extra):
    """Build a subclass of ``base`` with SHA-256 default signer kwargs."""
    if base is None:
        base = itsdangerous.Serializer

    return type(
        "SHA256" + base.__name__,
        (base,),
        {"default_signer_kwargs": {"digest_method": hashlib.sha256, **extra}},
    )


class TestDefaultSignerKwargs:
    @pytest.fixture(params=(None, pickle), ids=("json", "pickle"))
    def serializer_factory(self, request):
        cls = make_sha256_serializer_class()
        return partial(cls, secret_key="secret_key", serializer=request.param)

    @pytest.fixture()
    def serializer(self, serializer_factory):
        return serializer_factory()

    @pytest.fixture()
    def value(self):
        return {"id": 42}

    def test_base_default_is_empty(self):
        assert itsdangerous.Serializer.default_signer_kwargs == {}
        assert itsdangerous.Serializer("secret_key").signer_kwargs == {}

    def test_class_defaults_applied(self, serializer):
        assert serializer.signer_kwargs == {"digest_method": hashlib.sha256}

    def test_explicit_kwargs_override(self):
        cls = make_sha256_serializer_class(key_derivation="hmac")
        s = cls("secret_key", signer_kwargs={"key_derivation": "concat"})
        assert s.signer_kwargs == {
            "digest_method": hashlib.sha256,
            "key_derivation": "concat",
        }
        signer = s.make_signer()
        assert signer.digest_method is hashlib.sha256
        assert signer.key_derivation == "concat"

    def test_signer_kwargs_is_fresh_dict(self, serializer_factory):
        s = serializer_factory()
        cls = type(s)
        assert s.signer_kwargs["digest_method"] is hashlib.sha256
        assert s.signer_kwargs is not cls.default_signer_kwargs

        s.signer_kwargs["key_derivation"] = "hmac"
        assert cls.default_signer_kwargs == {"digest_method": hashlib.sha256}
        assert serializer_factory().signer_kwargs == {"digest_method": hashlib.sha256}

    def test_token_verifiable_with_sha256_signer(self, serializer, value):
        token = serializer.dumps(value)
        payload = itsdangerous.Signer(
            "secret_key", salt="itsdangerous", digest_method=hashlib.sha256
        ).unsign(token)
        assert serializer.load_payload(payload) == value

        with pytest.raises(itsdangerous.BadSignature):
            itsdangerous.Signer("secret_key", salt="itsdangerous").unsign(token)

    def test_file_round_trip_uses_sha256(self, serializer, value):
        f = cast(
            IO, BytesIO() if isinstance(serializer.dumps(value), bytes) else StringIO()
        )
        serializer.dump(value, f)
        f.seek(0)
        sha256_signer = itsdangerous.Signer(
            "secret_key", salt="itsdangerous", digest_method=hashlib.sha256
        )
        assert sha256_signer.validate(f.read())
        f.seek(0)
        assert serializer.load(f) == value

    def test_plain_serializer_rejects_token(self, serializer, value):
        token = serializer.dumps(value)
        plain = itsdangerous.Serializer("secret_key", serializer=serializer.serializer)

        with pytest.raises(itsdangerous.BadSignature) as exc_info:
            plain.loads(token)

        assert "does not match" in str(exc_info.value)
        payload = cast(bytes, exc_info.value.payload)
        assert serializer.load_payload(payload) == value

    def test_bare_class_fallback_uses_merged_kwargs(self):
        cls = make_sha256_serializer_class()
        s = cls(
            "secret_key",
            signer_kwargs={"key_derivation": "hmac"},
            fallback_signers=[itsdangerous.Signer],
        )
        signers = list(s.iter_unsigners())
        assert len(signers) == 2
        fallback = signers[1]
        assert type(fallback) is itsdangerous.Signer
        assert fallback.digest_method is hashlib.sha256
        assert fallback.key_derivation == "hmac"

    def test_dict_fallback_ignores_class_defaults(self, value):
        cls = make_sha256_serializer_class()
        s = cls("secret_key", fallback_signers=[{"key_derivation": "concat"}])
        primary, fallback = list(s.iter_unsigners())
        assert primary.digest_method is hashlib.sha256
        assert fallback.digest_method is itsdangerous.Signer.default_digest_method
        assert fallback.key_derivation == "concat"

        old = itsdangerous.Serializer(
            "secret_key", signer_kwargs={"key_derivation": "concat"}
        )
        assert s.loads(old.dumps(value)) == value

    def test_tuple_fallback_ignores_class_defaults(self, value):
        cls = make_sha256_serializer_class()
        s = cls(
            "secret_key",
            fallback_signers=[(itsdangerous.Signer, {"key_derivation": "hmac"})],
        )
        primary, fallback = list(s.iter_unsigners())
        assert primary.digest_method is hashlib.sha256
        assert fallback.digest_method is itsdangerous.Signer.default_digest_method
        assert fallback.key_derivation == "hmac"

        old = itsdangerous.Serializer(
            "secret_key", signer_kwargs={"key_derivation": "hmac"}
        )
        assert s.loads(old.dumps(value)) == value

    def test_timed_serializer_subclass(self, value):
        cls = make_sha256_serializer_class(itsdangerous.TimedSerializer)
        s = cls("secret_key")
        signer = s.make_signer()
        assert isinstance(signer, itsdangerous.TimestampSigner)
        assert signer.digest_method is hashlib.sha256

        with freeze_time("2024-01-01") as ft:
            token = s.dumps(value)
            assert s.loads(token, max_age=10) == value
            ft.tick(timedelta(seconds=11))

            with pytest.raises(itsdangerous.SignatureExpired) as exc_info:
                s.loads(token, max_age=10)

        assert "> 10 seconds" in str(exc_info.value)

    def test_url_safe_serializer_subclass(self, value):
        cls = make_sha256_serializer_class(itsdangerous.URLSafeSerializer)
        s = cls("secret_key")
        token = s.dumps(value)
        assert isinstance(token, str)
        assert s.loads(token) == value

        with pytest.raises(itsdangerous.BadSignature):
            itsdangerous.URLSafeSerializer("secret_key").loads(token)

    def test_url_safe_timed_hmac_round_trip(self, value):
        class HMACSerializer(itsdangerous.URLSafeTimedSerializer):
            default_signer_kwargs = {"key_derivation": "hmac"}

        s = HMACSerializer("secret_key", salt="activate")
        assert s.make_signer().key_derivation == "hmac"
        token = s.dumps(value)
        assert s.loads(token, max_age=60) == value

        with pytest.raises(itsdangerous.BadSignature):
            itsdangerous.URLSafeTimedSerializer("secret_key", salt="activate").loads(
                token
            )
