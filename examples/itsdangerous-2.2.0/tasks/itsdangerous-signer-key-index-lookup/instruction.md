# Report which secret key verified a signed value

## Motivation

`Signer` and `Serializer` support key rotation: `secret_key` can be a list of keys, oldest to newest. The newest key signs, and every key is tried when verifying. An application cannot currently tell *which* key verified a value. Without that, it cannot find cookies or tokens signed with an old key and re-issue them with the newest one, so old keys can never be safely removed from the list.

## Required behaviour

### `Signer.get_key_index(signed_value: str | bytes) -> int`

Add a public method `get_key_index` to `itsdangerous.signer.Signer`. It takes one argument, `signed_value`, which is a value as returned by `sign()`, given as `str` or `bytes`.

- It verifies the signature and returns the index into `self.secret_keys` of the key that verified it. Index `0` is the oldest key. The last index is the newest key, which is the one used for signing.
- Keys are tried from newest to oldest, and the first match is returned. If the same key appears more than once, the highest matching index is returned. For example, with keys `["a", "b", "a"]`, a value signed by `"a"` returns `2`.
- If the separator is not in the value, it raises `itsdangerous.exc.BadSignature`, the same as `unsign()`. The message has the form `No b'.' found in value` and must contain `No` and `found in value`.
- If no key verifies the signature, it raises `BadSignature` with a message containing `does not match`, the same as `unsign()`.
  - The exception's `payload` must be the value part, meaning the bytes before the last separator.
  - Example: a value `"value"` signed and then truncated by one character gives `payload == b"value"`.
- `TimestampSigner` inherits this method.
  - The timestamp is treated as part of the signed value.
  - The age is never checked, so there is no `max_age` and no `SignatureExpired`.
  - Example: a value signed in 2020 still returns its key index when the current time is 2100.

```python
signed = Signer("a").sign("value")
Signer(["a", "b"]).get_key_index(signed)  # 0 -> re-sign with the newest key
```

### `Serializer.get_key_index(s: str | bytes, salt: str | bytes | None = None) -> int`

Add a public method `get_key_index` to `itsdangerous.serializer.Serializer`. It takes `s`, a value returned by `dumps()`, and an optional `salt`.

- It accepts `s` as either `str` or `bytes`.
- It checks the signature using only the signer returned by `make_signer(salt)`.
  - `salt=None` means the serializer's own salt is used.
  - A different salt can be passed, the same way as with `dumps`/`loads`.
- It returns the index of the verifying key in `secret_keys`. A token just produced by `dumps()` returns `len(secret_keys) - 1`. This must hold for both the default JSON serializer and a binary serializer such as `pickle`.
- `fallback_signers` are **not** tried. A token that `loads()` accepts only through a fallback signer, such as a SHA-512 `digest_method` fallback, must raise `BadSignature` from `get_key_index`.
- The payload is not deserialized.
- Errors are the same as for `Signer.get_key_index`, all raised as `BadSignature`:
  - **Missing separator:** the message contains `found in value`.
  - **Bad or tampered signature:** the message contains `does not match`. The exception's `payload` is the serialized payload bytes, so `serializer.load_payload(exc.payload)` returns the original object.
  - **Wrong salt:** if the token was signed with a different salt from the one in use, `BadSignature` is raised.
- Timed serializers inherit this method and ignore the timestamp's age. This includes `TimedSerializer` and `itsdangerous.url_safe.URLSafeTimedSerializer`.
  - Example: a `URLSafeTimedSerializer("a")` token created in 2020, checked in 2100 by `URLSafeTimedSerializer(["a", "b"])`, returns `0`.
  - A token freshly created by that two-key serializer returns `1`.

### Compatibility

The following must behave exactly as they do now:

- `Signer.verify_signature`, `Signer.unsign`, `Signer.validate`
- `TimestampSigner.unsign`
- `Serializer.loads` and `loads_unsafe`
- the fallback signer handling in `loads`

Mark both new methods with `.. versionadded:: 2.3` in their docstrings.
