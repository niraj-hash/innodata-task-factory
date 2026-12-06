# Accept `datetime.timedelta` for `max_age`

Developers issuing time-limited tokens, such as password-reset links, currently have to convert durations to seconds by hand: `max_age=3600` instead of `max_age=timedelta(hours=1)`. That is harder to read and invites unit mistakes. Every place that takes `max_age` should also accept a `datetime.timedelta`.

## Required behaviour

The `max_age` parameter changes from `int | None` to `int | timedelta | None` in these methods:

- `itsdangerous.TimestampSigner.unsign(signed_value, max_age=None, return_timestamp=False)`. Update both typing overloads as well.
- `itsdangerous.TimestampSigner.validate(signed_value, max_age=None) -> bool`
- `itsdangerous.TimedSerializer.loads(s, max_age=None, return_timestamp=False, salt=None)`
- `itsdangerous.TimedSerializer.loads_unsafe(s, max_age=None, salt=None)`

`itsdangerous.URLSafeTimedSerializer` inherits these methods and must support `timedelta` the same way.

### Conversion

- A `timedelta` is interpreted as its total number of seconds.
- If that number is a whole number of seconds, the result must be identical to passing the equivalent `int`, including the exception message.
  - Example: a token 11 seconds old checked with `max_age=timedelta(seconds=10)` raises `SignatureExpired` with exactly the same message as `max_age=10`, which is `Signature age 11 > 10 seconds`.
- Fractional seconds are respected. With `max_age=timedelta(seconds=1.5)`, a token 2 seconds old raises `SignatureExpired`.
- `max_age=timedelta(0)` accepts a token signed in the same second (age 0).

### Expiry

When the token is older than `max_age`:

- `SignatureExpired` is raised, as it is today for ints.
- The message starts with `Signature age` and contains `>`.
- `date_signed` is set to the aware UTC `datetime` of signing.
- `payload` is set to the unsigned value. For `unsign` this is the raw bytes value, e.g. `b"value"`. For serializers it is the payload that `load_payload` can decode.

`return_timestamp=True` works with a `timedelta`. For a valid token it returns `(value, datetime_signed)`.

### Negative values

A negative `max_age` must raise `ValueError` whose message contains `max_age`, e.g. `max_age must not be negative, got ...`. This applies to both a negative `timedelta` and a negative number.

- This is a behaviour change. Previously `max_age=-1` made every token appear expired (`SignatureExpired`). It must now raise `ValueError`.
- Validate `max_age` up front, so the error is raised even for a validly signed token.
- `ValueError` is not a `BadSignature`, so it must propagate out of `validate`, `TimedSerializer.loads` and `loads_unsafe` rather than being swallowed. For example, `serializer.loads(token, max_age=timedelta(hours=-1))` raises `ValueError`.

### Serializers and `validate`

- `TimedSerializer.loads` accepts a `timedelta`:
  - It returns the loaded value when the token is within the limit.
  - It raises `SignatureExpired` (with `date_signed` and `payload` set) when the token is too old.
  - As before, `SignatureExpired` stops the loop; fallback signers are not tried.
- `loads_unsafe` with a `timedelta` returns:
  - `(True, value)` for a valid token.
  - `(False, value)` for an expired one.
- `TimestampSigner.validate` with a `timedelta` returns `True` for a token within the limit and `False` for an expired one.

### Existing behaviour

- `max_age=None` still disables the age check.
- Non-negative `int` values behave exactly as before, with the same messages.
- The existing check that raises `SignatureExpired` for tokens with a negative age (timestamp in the future) is unchanged.
- All existing timed signer and serializer behaviour must keep working.

## Example

```python
from datetime import timedelta
from itsdangerous import URLSafeTimedSerializer

s = URLSafeTimedSerializer("secret-key")
token = s.dumps({"user_id": 42})
s.loads(token, max_age=timedelta(hours=1))  # {'user_id': 42}
```
