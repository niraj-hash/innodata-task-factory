# Task Factory run report: pallets/itsdangerous

- Base: `2.2.0` = `096c8d42545d3b68ea21a4f890fb2b2d8979c0bd` (2024-04-16T14:19:20-07:00)
- Environment image: `python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016`
- Model: `claude-opus-5-5`; factory 0.1.0
- Started 2026-12-06T07:43:08+00:00, finished 2026-12-06T07:54:04+00:00
- Baseline: 297 tests collected, 297 pass in every clean run (these are pass_to_pass)

## Tasks

| Task | Category | Feature tests | Solution lines | Repair rounds | nop | oracle | Mutants killed |
|---|---|---|---|---|---|---|---|
| `itsdangerous-default-signer-kwargs-attribute` | serializer_configuration_and_salts | 18 | 19 | 1 | 0.0 ✓ | 1.0 ✓ | 5/5 |
| `itsdangerous-max-age-timedelta` | timestamp_and_expiry_rules | 16 | 74 | 1 | 0.0 ✓ | 1.0 ✓ | 16/16 |
| `itsdangerous-max-payload-size-limit` | payload_serialization_and_compression | 28 | 75 | 1 | 0.0 ✓ | 1.0 ✓ | 23/24 |
| `itsdangerous-signature-expired-age-attributes` | error_reporting_and_exceptions | 15 | 30 | 1 | 0.0 ✓ | 1.0 ✓ | 6/6 |
| `itsdangerous-signer-key-index-lookup` | key_rotation_and_fallbacks | 23 | 76 | 1 | 0.0 ✓ | 1.0 ✓ | 14/16 |

- **itsdangerous-default-signer-kwargs-attribute**: Add default_signer_kwargs class attribute to Serializer. As a developer defining an app-wide serializer subclass, for example one that always uses SHA-256 with hmac key derivation, I want to set signer options once on the class. Otherwise every instantiation has to repeat signer_kwargs.
- **itsdangerous-max-age-timedelta**: Accept datetime.timedelta for max_age. As a web developer issuing password-reset links, I want to write max_age=timedelta(hours=1) rather than computing 3600 by hand. It reads more clearly and avoids unit mistakes.
- **itsdangerous-max-payload-size-limit**: Add max_payload_size limit for loaded payloads. As a developer accepting signed tokens from clients, I want to cap how large a decoded payload may be. Then a validly signed but huge payload, or a zlib bomb in a URL-safe token, cannot make my server allocate excessive memory.
- **itsdangerous-signature-expired-age-attributes**: Expose age and max_age on SignatureExpired. As a developer showing users 'your link expired 3 hours ago', or logging how stale rejected tokens are, I want the exception to carry the computed age and the limit. Parsing the message string is brittle.
- **itsdangerous-signer-key-index-lookup**: Report which secret key verified a signed value. As a Django/Flask developer rotating secret keys, I want to know whether a cookie was verified by an old key so I can transparently re-issue it with the newest key. Without that, old keys can never be safely retired.

## Validation matrix (Harbor 0.25)

| Task | Agent | Reward | Expected | Result | Seconds |
|---|---|---|---|---|---|
| `itsdangerous-default-signer-kwargs-attribute` | nop | 0.0 | 0.0 | OK | 9.0 |
| `itsdangerous-default-signer-kwargs-attribute` | oracle | 1.0 | 1.0 | OK | 9.0 |
| `itsdangerous-max-age-timedelta` | nop | 0.0 | 0.0 | OK | 7.6 |
| `itsdangerous-max-age-timedelta` | oracle | 1.0 | 1.0 | OK | 7.8 |
| `itsdangerous-max-payload-size-limit` | nop | 0.0 | 0.0 | OK | 7.4 |
| `itsdangerous-max-payload-size-limit` | oracle | 1.0 | 1.0 | OK | 7.4 |
| `itsdangerous-signature-expired-age-attributes` | nop | 0.0 | 0.0 | OK | 7.3 |
| `itsdangerous-signature-expired-age-attributes` | oracle | 1.0 | 1.0 | OK | 7.3 |
| `itsdangerous-signer-key-index-lookup` | nop | 0.0 | 0.0 | OK | 7.4 |
| `itsdangerous-signer-key-index-lookup` | oracle | 1.0 | 1.0 | OK | 7.5 |

## Mutation testing

Each mutant is the reference solution with one deliberate defect, graded exactly like a Harbor trial. Killed = reward below 1.0.

- `itsdangerous-default-signer-kwargs-attribute`: 5/5 killed (score 1.0); hunk drops 2/2, operator flips 1/1, statement deletions 2/2; 1 equivalent hunk drops (docstrings, type annotations or @overload stubs only) not counted
- `itsdangerous-max-age-timedelta`: 16/16 killed (score 1.0); hunk drops 4/4, operator flips 5/5, statement deletions 7/7; 5 equivalent hunk drops (docstrings, type annotations or @overload stubs only) not counted
- `itsdangerous-max-payload-size-limit`: 23/24 killed (score 0.958); hunk drops 8/8, operator flips 8/9, statement deletions 7/7; 7 equivalent hunk drops (docstrings, type annotations or @overload stubs only) not counted
  - survived: <= -> < at src/itsdangerous/url_safe.py:67: 'if len(rv) <= self.max_payload_size and not d.eof:' -> 'if len(rv) < self.max_payload_size and not d.eof:'
- `itsdangerous-signature-expired-age-attributes`: 6/6 killed (score 1.0); hunk drops 3/3, operator flips 0/0, statement deletions 3/3; 0 equivalent hunk drops (docstrings, type annotations or @overload stubs only) not counted
- `itsdangerous-signer-key-index-lookup`: 14/16 killed (score 0.875); hunk drops 2/2, operator flips 2/2, statement deletions 10/12; 0 equivalent hunk drops (docstrings, type annotations or @overload stubs only) not counted
  - survived: delete `return` statement at src/itsdangerous/signer.py:235: 'return None'
  - survived: delete `return` statement at src/itsdangerous/signer.py:245: 'return None'

## Repository profile

Source: **derived** (derived by the model from the repository).
Users: Python web application developers (e.g. Flask/Django users) who sign tokens, cookies, and URLs. Test helpers: pytest fixtures `serializer_factory`, `serializer`, and `value` in the TestSerializer class (parametrized over Serializer and partial(Serializer, serializer=pickle)), the `coerce_str` helper for str/bytes-agnostic assertions, functools.partial for building configured serializers/signers, io.BytesIO/StringIO for dump/load file tests, pytest.raises with exc_info to inspect BadSignature.payload / BadPayload.original_error, and freezegun-style time control used in the timed tests. Typical interactions: Key rotation via a list of secret_keys (newest signs, all verify), fallback_signers iterated by Serializer.iter_unsigners, TimestampSigner max_age / return_timestamp and SignatureExpired / BadTimeSignature.date_signed, URLSafeSerializerMixin zlib compression and base64 payload encoding, Salt and key_derivation (concat, django-concat, hmac, none) in Signer.derive_key, loads_unsafe returning (valid, payload) via BadSignature.payload.

Variation categories:

- `signing_algorithms_and_key_derivation`: How signatures and signing keys are computed, e.g. a new key_derivation mode, a pluggable SigningAlgorithm option, truncated signature length, per-key digest methods
- `key_rotation_and_fallbacks`: How multiple keys and fallback signers are selected and tried, e.g. reporting which key verified a token, key ids embedded in tokens, re-signing with the newest key, ordering/limiting fallback attempts
- `timestamp_and_expiry_rules`: Time-based validation behaviour, e.g. allowed clock skew for future timestamps, max_age as timedelta, not-before times, returning age, custom time sources
- `payload_serialization_and_compression`: How objects become payload bytes and back, e.g. configurable compression threshold or algorithm, serializer loads kwargs, custom JSON types, payload size limits
- `token_format_and_encoding`: Shape of the signed string and its encoding utilities, e.g. configurable separators per part, padding handling in base64_decode, prefix/version markers, strict vs lenient decoding of malformed input
- `error_reporting_and_exceptions`: What information exceptions carry and when each is raised, e.g. richer attributes on BadSignature/BadPayload, distinguishing malformed vs tampered tokens, consistent exception chaining
- `unsafe_and_inspection_apis`: Ways to inspect or partially load tokens without full trust, e.g. loads_unsafe returning timestamps, peeking at the signing time or salt, validate() variants returning reasons
- `serializer_configuration_and_salts`: Constructor and per-call options on Serializer and its subclasses, e.g. per-call salt namespaces, default signer_kwargs inheritance, dump/load file helpers, typed str/bytes output control

## Ideation and selection

14 ideas proposed, 0 rejected by the screens, 5 selected (one per category).

- variation check: distinct = True; overlapping pairs: none

## Failures and automatic repairs

None.

## Manual fixes

None. Every file in tasks/ was written by the pipeline.

## Model usage

| Stage | Requests | Input | Output | Cache write | Cache read |
|---|---|---|---|---|---|
| profile | 1 | 4 | 1,080 | 29,274 | 0 |
| ideate | 1 | 4 | 21,996 | 31,251 | 0 |
| variation | 1 | 4 | 22 | 30,338 | 0 |
| implement | 46 | 102 | 47,825 | 189,463 | 1,613,404 |
| instruct | 5 | 20 | 9,848 | 58,190 | 113,060 |
| review | 5 | 20 | 3,282 | 59,403 | 115,704 |

Estimated cost: $4.04 (list prices; check current pricing).

## Timings (seconds)

- image: 6.3
- baseline: 1.5
- profile: 13.7
- ideate: 198.1
- tasks: 234.3
- harbor: 39.2
- mutation: 78.4
