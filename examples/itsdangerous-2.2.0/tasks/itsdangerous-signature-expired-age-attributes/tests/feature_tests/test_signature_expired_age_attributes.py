from datetime import datetime
from datetime import timedelta
from datetime import timezone
from functools import partial

import pytest
from freezegun import freeze_time

from itsdangerous.exc import BadSignature
from itsdangerous.exc import BadTimeSignature
from itsdangerous.exc import SignatureExpired
from itsdangerous.timed import TimedSerializer
from itsdangerous.timed import TimestampSigner
from itsdangerous.url_safe import URLSafeTimedSerializer


@pytest.fixture()
def ts():
    return datetime(2011, 6, 24, 0, 9, 5, tzinfo=timezone.utc)


@pytest.fixture()
def freeze(ts):
    with freeze_time(ts) as ft:
        yield ft


@pytest.fixture()
def signer_factory():
    return partial(TimestampSigner, secret_key="secret-key")


@pytest.fixture()
def signer(signer_factory):
    return signer_factory()


def _expired(signer, signed, max_age):
    with pytest.raises(SignatureExpired) as exc_info:
        signer.unsign(signed, max_age=max_age)

    return exc_info.value


class TestManualConstruction:
    def test_defaults_are_none(self):
        exc = SignatureExpired("x")
        assert exc.age is None
        assert exc.max_age is None

    def test_stores_age_and_max_age(self, ts):
        exc = SignatureExpired("msg", b"payload", ts, age=20, max_age=10)
        assert exc.message == "msg"
        assert exc.payload == b"payload"
        assert exc.date_signed == ts
        assert exc.age == 20
        assert exc.max_age == 10

    def test_subclass_relationships_unchanged(self):
        exc = SignatureExpired("x", age=-5, max_age=10)
        assert isinstance(exc, BadTimeSignature)
        assert isinstance(exc, BadSignature)
        assert exc.age == -5


class TestTimestampSignerUnsign:
    def test_expired_age_and_max_age(self, signer, freeze):
        signed = signer.sign("value")
        freeze.tick(timedelta(seconds=20))
        exc = _expired(signer, signed, 10)
        assert exc.age == 20
        assert exc.max_age == 10

    def test_age_uses_get_timestamp(self, freeze):
        class FixedSigner(TimestampSigner):
            now = 1_000_000

            def get_timestamp(self):
                return self.now

        signer = FixedSigner("secret-key")
        signed = signer.sign("value")
        signer.now += 123
        exc = _expired(signer, signed, 100)
        assert exc.age == 123
        assert exc.max_age == 100

    def test_max_age_zero(self, signer, freeze):
        signed = signer.sign("value")
        freeze.tick(timedelta(seconds=1))
        exc = _expired(signer, signed, 0)
        assert exc.age == 1
        assert exc.max_age == 0

    def test_future_timestamp_negative_age(self, signer, freeze):
        signed = signer.sign("value")
        freeze.tick(timedelta(seconds=-5))
        exc = _expired(signer, signed, 10)
        assert exc.age == -5
        assert exc.max_age == 10

    def test_expired_message_unchanged(self, signer, freeze):
        signed = signer.sign("value")
        freeze.tick(timedelta(seconds=20))
        exc = _expired(signer, signed, 10)
        assert "Signature age 20 > 10 seconds" in str(exc)
        assert exc.age == 20

    def test_future_message_unchanged(self, signer, freeze):
        signed = signer.sign("value")
        freeze.tick(timedelta(seconds=-5))
        exc = _expired(signer, signed, 10)
        assert "Signature age -5 < 0 seconds" in str(exc)
        assert exc.max_age == 10

    def test_date_signed_and_payload_unchanged(self, signer, ts, freeze):
        signed = signer.sign("value")
        freeze.tick(timedelta(seconds=20))
        exc = _expired(signer, signed, 10)
        assert exc.date_signed == ts
        assert exc.payload == b"value"
        assert (exc.age, exc.max_age) == (20, 10)

    def test_bad_time_signature_has_no_age(self, signer, freeze):
        signed = signer.sign("value")
        freeze.tick(timedelta(seconds=20))
        expired = _expired(signer, signed, 10)
        assert expired.age == 20

        tampered = signed.replace(b"value", b"other", 1)

        with pytest.raises(BadTimeSignature) as exc_info:
            signer.unsign(tampered, max_age=10)

        assert not isinstance(exc_info.value, SignatureExpired)
        assert not hasattr(exc_info.value, "age")
        assert not hasattr(exc_info.value, "max_age")


class TestSerializers:
    @pytest.fixture(
        params=(
            partial(TimedSerializer, secret_key="secret_key"),
            partial(URLSafeTimedSerializer, secret_key="secret_key"),
        ),
        ids=("timed", "url_safe_timed"),
    )
    def serializer(self, request):
        return request.param()

    @pytest.fixture()
    def value(self):
        return {"id": 42}

    def test_loads_exposes_attributes(self, serializer, value, ts, freeze):
        signed = serializer.dumps(value)
        freeze.tick(timedelta(seconds=20))

        with pytest.raises(SignatureExpired) as exc_info:
            serializer.loads(signed, max_age=10)

        exc = exc_info.value
        assert exc.age == 20
        assert exc.max_age == 10
        assert exc.date_signed == ts
        assert serializer.load_payload(exc.payload) == value

    def test_loads_return_timestamp_exposes_attributes(self, serializer, value, freeze):
        signed = serializer.dumps(value)
        freeze.tick(timedelta(seconds=-5))

        with pytest.raises(SignatureExpired) as exc_info:
            serializer.loads(signed, max_age=10, return_timestamp=True)

        assert exc_info.value.age == -5
        assert exc_info.value.max_age == 10
