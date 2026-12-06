import pickle
from datetime import timedelta
from functools import partial

import pytest

from itsdangerous.exc import SignatureExpired
from test_itsdangerous.test_timed import FreezeMixin


class TestTimestampSignerTimedelta(FreezeMixin):
    @pytest.fixture()
    def signer(self):
        from itsdangerous import TimestampSigner

        return TimestampSigner(secret_key="secret-key")

    def test_valid_within_timedelta(self, signer, freeze):
        signed = signer.sign("value")
        freeze.tick(timedelta(seconds=5))
        assert signer.unsign(signed, max_age=timedelta(seconds=10)) == b"value"

    def test_expired_timedelta(self, signer, ts, freeze):
        signed = signer.sign("value")
        freeze.tick(timedelta(seconds=11))

        with pytest.raises(SignatureExpired) as exc_info:
            signer.unsign(signed, max_age=timedelta(seconds=10))

        assert exc_info.value.date_signed == ts
        assert exc_info.value.payload == b"value"

    def test_expired_message(self, signer, freeze):
        signed = signer.sign("value")
        freeze.tick(timedelta(seconds=11))

        with pytest.raises(SignatureExpired) as exc_info:
            signer.unsign(signed, max_age=timedelta(seconds=10))

        message = str(exc_info.value)
        assert message.startswith("Signature age")
        assert ">" in message

    def test_same_as_int(self, signer, freeze):
        signed = signer.sign("value")
        freeze.tick(timedelta(seconds=11))

        with pytest.raises(SignatureExpired) as int_info:
            signer.unsign(signed, max_age=10)

        with pytest.raises(SignatureExpired) as td_info:
            signer.unsign(signed, max_age=timedelta(seconds=10))

        assert str(td_info.value) == str(int_info.value)
        assert td_info.value.date_signed == int_info.value.date_signed

    def test_fractional_seconds(self, signer, freeze):
        signed = signer.sign("value")
        freeze.tick(timedelta(seconds=2))

        with pytest.raises(SignatureExpired):
            signer.unsign(signed, max_age=timedelta(seconds=1.5))

    def test_zero_timedelta_allows_fresh_token(self, signer):
        signed = signer.sign("value")
        assert signer.unsign(signed, max_age=timedelta(0)) == b"value"

    def test_return_timestamp(self, signer, ts, freeze):
        signed = signer.sign("value")
        freeze.tick(timedelta(seconds=5))
        result = signer.unsign(
            signed, max_age=timedelta(seconds=10), return_timestamp=True
        )
        assert result == (b"value", ts)

    def test_negative_timedelta(self, signer):
        signed = signer.sign("value")

        with pytest.raises(ValueError, match="max_age"):
            signer.unsign(signed, max_age=timedelta(seconds=-1))

    def test_negative_int(self, signer):
        signed = signer.sign("value")

        with pytest.raises(ValueError, match="max_age"):
            signer.unsign(signed, max_age=-1)

    def test_validate_true(self, signer, freeze):
        signed = signer.sign("value")
        freeze.tick(timedelta(seconds=5))
        assert signer.validate(signed, max_age=timedelta(seconds=10)) is True

    def test_validate_false(self, signer, freeze):
        signed = signer.sign("value")
        freeze.tick(timedelta(seconds=11))
        assert signer.validate(signed, max_age=timedelta(seconds=10)) is False


class TestTimedSerializerTimedelta(FreezeMixin):
    @pytest.fixture()
    def serializer(self):
        import itsdangerous

        return partial(itsdangerous.TimedSerializer, serializer=pickle)(
            secret_key="secret-key"
        )

    @pytest.fixture()
    def url_safe_serializer(self):
        import itsdangerous

        return itsdangerous.URLSafeTimedSerializer(secret_key="secret-key")

    @pytest.fixture()
    def value(self):
        return {"id": 42}

    def test_loads_valid(self, serializer, value, freeze):
        signed = serializer.dumps(value)
        freeze.tick(timedelta(seconds=5))
        assert serializer.loads(signed, max_age=timedelta(seconds=10)) == value

    def test_loads_expired(self, serializer, value, ts, freeze):
        signed = serializer.dumps(value)
        freeze.tick(timedelta(seconds=11))

        with pytest.raises(SignatureExpired) as exc_info:
            serializer.loads(signed, max_age=timedelta(seconds=10))

        assert exc_info.value.date_signed == ts
        assert serializer.load_payload(exc_info.value.payload) == value

    def test_loads_negative(self, serializer, value):
        signed = serializer.dumps(value)

        with pytest.raises(ValueError, match="max_age"):
            serializer.loads(signed, max_age=timedelta(hours=-1))

    def test_url_safe_loads_unsafe_expired(self, url_safe_serializer, value, freeze):
        signed = url_safe_serializer.dumps(value)
        freeze.tick(timedelta(seconds=11))
        result = url_safe_serializer.loads_unsafe(
            signed, max_age=timedelta(seconds=10)
        )
        assert result == (False, value)

    def test_url_safe_loads_unsafe_valid(self, url_safe_serializer, value, freeze):
        signed = url_safe_serializer.dumps(value)
        freeze.tick(timedelta(seconds=5))
        result = url_safe_serializer.loads_unsafe(
            signed, max_age=timedelta(seconds=10)
        )
        assert result == (True, value)
