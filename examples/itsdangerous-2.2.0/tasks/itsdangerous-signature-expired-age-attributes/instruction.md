# Expose `age` and `max_age` on `SignatureExpired`

When a timed token is rejected for being too old (or from the future), applications often want to tell the user something like "your link expired 3 hours ago", or log how stale rejected tokens are. Right now the only place this information appears is the exception message, and parsing that string is brittle. `SignatureExpired` should carry the computed age and the limit that was enforced as structured attributes.

## Required behaviour

### `itsdangerous.exc.SignatureExpired` (also exported as `itsdangerous.SignatureExpired`)

The constructor gains two new optional parameters, appended after the existing ones:

```python
SignatureExpired(
    message: str,
    payload: t.Any | None = None,
    date_signed: datetime | None = None,
    age: int | None = None,
    max_age: int | None = None,
)
```

- The existing positional order (`message`, `payload`, `date_signed`) is unchanged. `age` and `max_age` can be passed by keyword.
- The instance exposes `age` and `max_age` attributes holding the given values. Both default to `None`, so `SignatureExpired("x").age is None` and `.max_age is None`.
- `message`, `payload` and `date_signed` behave exactly as before.
- `SignatureExpired` remains a subclass of `BadTimeSignature`, which remains a subclass of `BadSignature`.
- Only `SignatureExpired` gets these attributes. `BadTimeSignature`, `BadSignature` and the other exceptions must **not** have an `age` or `max_age` attribute. For example, `hasattr(exc, "age")` must be `False` for a plain `BadTimeSignature`.

### `TimestampSigner.unsign`

Whenever `unsign` raises `SignatureExpired`, the exception must have both attributes populated:

- `age` is the integer age in seconds, computed as the signer's `get_timestamp()` at check time minus the timestamp stored in the token. Because it uses `get_timestamp()`, a subclass that overrides `get_timestamp` determines the age.
- `max_age` is the `max_age` argument that was passed to `unsign`.

This applies in both existing expiry cases:

1. **Too old** (`age > max_age`). For example, a token signed 20 seconds ago and checked with `max_age=10` gives `age == 20` and `max_age == 10`. A token 1 second old checked with `max_age=0` also expires, giving `age == 1` and `max_age == 0`.
2. **Timestamp in the future** (`age < 0`). `age` is the negative value. For example, if the clock is now 5 seconds before the signing time and `max_age=10`, then `age == -5` and `max_age == 10`.

Everything else about these exceptions must stay as it is now:

- The messages are unchanged and must still contain `Signature age 20 > 10 seconds` and `Signature age -5 < 0 seconds` respectively (with the actual numbers substituted).
- `date_signed` is still the timezone-aware UTC datetime when the token was signed.
- `payload` is still the unsigned value without the timestamp, e.g. `b"value"`.

A tampered token (bad signature) still raises `BadTimeSignature` and not `SignatureExpired`, even when `max_age` is given. That exception has no `age` or `max_age` attributes.

### Serializers

`TimedSerializer.loads` and `URLSafeTimedSerializer.loads` must surface the same populated `SignatureExpired` (with `age`, `max_age`, `date_signed` and `payload` set) to the caller. This must hold both with and without `return_timestamp=True`. The exception's `payload` must still be loadable with the serializer's `load_payload`.

## Example

```python
from itsdangerous import URLSafeTimedSerializer, SignatureExpired

s = URLSafeTimedSerializer("secret-key")
token = s.dumps({"id": 42})
# ... 20 seconds later ...
try:
    s.loads(token, max_age=10)
except SignatureExpired as e:
    print(e.age, e.max_age)   # 20 10
    print(e.date_signed)      # when it was signed
```

All existing behaviour of signing, unsigning, serializers and exceptions must keep working unchanged.
