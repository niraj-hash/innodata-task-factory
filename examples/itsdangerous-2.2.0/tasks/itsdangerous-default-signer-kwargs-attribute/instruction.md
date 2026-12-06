# Add a `default_signer_kwargs` class attribute to `Serializer`

When an application defines its own serializer subclass, for example one that always signs with SHA-256 and uses `hmac` key derivation, there is currently no way to set signer options on the class. `default_signer` lets a subclass choose the signer *class*, but the keyword arguments for that signer must be passed as `signer_kwargs=...` on every instantiation. A subclass should be able to declare them once.

## Required behaviour

Add a class attribute `default_signer_kwargs: dict[str, Any]` to `itsdangerous.Serializer`, next to `default_signer`.

- **Default value.** `Serializer.default_signer_kwargs == {}`. With no subclass override and no `signer_kwargs` argument, `Serializer("key").signer_kwargs == {}`, the same as today.

- **Merging.** The constructor signature does not change, and `signer_kwargs` still defaults to `None`. After construction, `instance.signer_kwargs` must equal the class's `default_signer_kwargs` with the explicit `signer_kwargs` argument merged over it. Explicitly passed keys take precedence over the class defaults. For example, with class defaults `{"digest_method": hashlib.sha256, "key_derivation": "hmac"}` and `signer_kwargs={"key_derivation": "concat"}`, the instance's `signer_kwargs` is `{"digest_method": hashlib.sha256, "key_derivation": "concat"}`.

- **Independent dict.** `instance.signer_kwargs` must always be a new dict, never the class attribute object itself. Mutating one instance's `signer_kwargs` must not change `default_signer_kwargs` or affect instances created later.

- **Signing.** `make_signer()` (and therefore `dumps`, `loads`, `dump` and `load`) uses the merged kwargs. Example: a subclass with `default_signer_kwargs = {"digest_method": hashlib.sha256}` produces tokens with these properties:
  - `Signer("secret_key", salt="itsdangerous", digest_method=hashlib.sha256)` accepts them.
  - A default (SHA-1) `Signer` with the same key and salt rejects them.
  - A plain `itsdangerous.Serializer` with the same key and data serializer rejects them on `loads`. It raises `BadSignature` whose message contains `does not match`, and whose `.payload` still holds the unsigned payload, which the subclass's `load_payload` can decode.

- **Fallback signers.** `iter_unsigners` must behave as follows:
  - A bare `Signer` class in `fallback_signers` is instantiated with the merged `signer_kwargs`, so it picks up both the class defaults and the explicit overrides.
  - A dict entry, or a `(SignerClass, kwargs)` tuple entry, uses only its own kwargs and does **not** inherit `default_signer_kwargs`. For example, its `digest_method` is still `Signer.default_digest_method`. This means a SHA-256 subclass with `fallback_signers=[{"key_derivation": "concat"}]` can still load tokens made by `Serializer("secret_key", signer_kwargs={"key_derivation": "concat"})`. The same applies to the tuple form with `"hmac"`.
  - The primary signer still uses the merged kwargs.

- **Other serializer classes.** The attribute is inherited and must work for subclasses of `TimedSerializer`, `URLSafeSerializer` and `URLSafeTimedSerializer`:
  - **`TimedSerializer` subclass:** `make_signer()` returns a `TimestampSigner` with the configured `digest_method`. `loads(token, max_age=10)` works within the age limit. Once the age is exceeded it raises `SignatureExpired`, whose message contains `> 10 seconds`; this is the existing message format.
  - **`URLSafeSerializer` subclass:** `dumps` still returns a `str`, round-trips correctly, and its tokens are rejected (`BadSignature`) by a plain `URLSafeSerializer` with the same key.
  - **`URLSafeTimedSerializer` subclass:** with `default_signer_kwargs = {"key_derivation": "hmac"}` and `salt="activate"`, `make_signer().key_derivation == "hmac"`, and `loads(token, max_age=60)` round-trips. A plain `URLSafeTimedSerializer("secret_key", salt="activate")` rejects its tokens with `BadSignature`.

## Example

```python
import hashlib
from itsdangerous import URLSafeTimedSerializer

class AppSerializer(URLSafeTimedSerializer):
    default_signer_kwargs = {"digest_method": hashlib.sha256, "key_derivation": "hmac"}

s = AppSerializer("secret", salt="activate")
token = s.dumps({"id": 42})
s.loads(token, max_age=3600)
```

## Compatibility

All existing behaviour must keep working unchanged when `default_signer_kwargs` is not overridden. This includes the `signer_kwargs` argument, `default_signer`, `fallback_signers` and key rotation, the existing exception types and messages, and the loads/dumps behaviour of all serializer classes. Update the docstrings for the `signer_kwargs` parameter and for the new attribute to describe the merge.
