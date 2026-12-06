# Add a `max_payload_size` limit for loaded payloads

When an application accepts signed tokens from clients, nothing currently limits how large a decoded payload can be. A validly signed but very large payload is handed straight to the data serializer. A URL-safe token can also carry a tiny zlib "bomb" that inflates to many megabytes during `loads`. Developers should be able to cap the payload size so a token cannot make the server allocate excessive memory.

## Required behaviour

### New argument and attributes on `Serializer`

- `itsdangerous.Serializer` accepts a new keyword argument, `max_payload_size: int | None = None`.
  - Add it as the last parameter of `__init__`, including every typed overload.
  - Subclasses inherit it, so `URLSafeSerializer(..., max_payload_size=...)`, `TimedSerializer` and `URLSafeTimedSerializer` accept it too.
- New class attribute: `Serializer.default_max_payload_size: int | None = None`.
- New instance attribute: `max_payload_size`.
  - If the argument is `None`, the instance uses the class's `default_max_payload_size`.
  - `None` means no limit, which is the default.
  - A subclass that sets `default_max_payload_size = 10` gets a limit of 10. An explicit argument (for example `max_payload_size=100`) overrides the class default.
- If the resulting value is not `None` and is `<= 0`, raise `ValueError`. The message must mention `max_payload_size`, for example `'max_payload_size' must be greater than 0 or None.`. This applies whether the value was passed in or came from the class default.

### Loading

- What is measured: the bytes that would be handed to the data serializer's `loads`.
- Limit: a payload whose length is greater than `max_payload_size` is rejected. A payload of exactly `max_payload_size` bytes loads normally.
- Rejection: `load_payload` raises `itsdangerous.BadPayload`.
  - The message contains `exceeds the maximum size`, for example `Could not load the payload because it exceeds the maximum size of N bytes.`.
  - Its `original_error` is `None`.
  - The data serializer's `loads` must not be called for an oversized payload.
- Order of checks: the size check happens after signature verification. A tampered token still raises `BadSignature`, even if its payload is oversized.
- Signing: `dumps` is not limited. Its output is identical with or without a limit.

### URL-safe serializers

- For `URLSafeSerializer` and `URLSafeTimedSerializer`, the limit applies to the payload after base64 decoding and zlib decompression. This is the JSON bytes, so a value of `"a" * 1000` has a size of 1002.
  - A small compressed token whose decompressed payload exceeds the limit raises the `BadPayload` described above.
  - A compressed token whose decompressed size is exactly the limit loads fine.
- When a limit is set, decompression must never fully inflate an oversized stream.
  - Stop producing output once the limit has clearly been exceeded.
  - Example: with `max_payload_size=1000`, a validly signed token containing `zlib.compress(b"0" * 10_000_000)` must raise `BadPayload` (`exceeds the maximum size`) while using well under 1 MB of peak memory.
- A truncated or incomplete zlib stream must still raise `BadPayload` whose `original_error` is a `zlib.error`, as it does today. This applies when a limit is set and the truncated data is under the limit.
- Without a limit, decompression behaves exactly as before.

### `loads_unsafe`

`loads_unsafe` returns `(False, None)` for an oversized payload, whether the signature is valid or invalid. A valid signature with an oversized payload must not raise.

Other `loads_unsafe` behaviour stays unchanged. In particular, a validly signed payload that fails to deserialize for reasons other than size still propagates its `BadPayload` exactly as it does now.

### Compatibility

With the default (`None`), all existing behaviour of `Serializer`, `TimedSerializer`, `URLSafeSerializer` and `URLSafeTimedSerializer` must keep working unchanged. This covers the json and pickle serializers, fallback signers, key rotation and timestamps.

## Example

```python
from itsdangerous import URLSafeSerializer, BadPayload

s = URLSafeSerializer("secret", max_payload_size=1000)
token = URLSafeSerializer("secret").dumps("a" * 5000)

try:
    s.loads(token)
except BadPayload as e:
    print(e)  # ...exceeds the maximum size of 1000 bytes.

s.loads_unsafe(token)  # (False, None)
```
