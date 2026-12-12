# Authentication, sessions and devices (M1)

Status: implemented and tested in M1. Code: `backend/app/modules/auth/`, `backend/app/api/v1/auth.py`,
`backend/app/api/v1/users.py`, Android `core/session/`, `core/network/AuthNetwork.kt`, `feature/auth/`.

## Sign-in flow

```
App                                   API                                   OTP provider
 | POST /auth/otp/request {identifier} |                                          |
 |------------------------------------>| normalise (E.164 / lower-case email)      |
 |                                     | rate limits (identifier, IP, cooldown)    |
 |                                     | store challenge: HMAC(pepper, code)       |
 |                                     |----------------------------------------->| deliver code
 | 202 {challenge_id, masked dest.,    |                                          |
 |      expires_in, resend_available}  |                                          |
 | POST /auth/otp/verify               |                                          |
 |   {challenge_id, code, device}      |                                          |
 |------------------------------------>| constant-time compare, attempts counter   |
 |                                     | create user + identity on first sign-in   |
 |                                     | create auth_session (device record)       |
 | 200 {access, refresh, session_id,   |                                          |
 |      user_id, needs_profile}        |                                          |
```

- The response to `otp/request` is identical whether or not an account exists (no account
  enumeration). The code is **never** returned by any API, in any environment.
- Codes: 6 digits from `secrets`, valid 10 minutes, 5 attempts, stored only as
  `HMAC-SHA256(pepper, challenge-scoped code)`.
- Limits (configurable, `MEALTH_OTP_*`): 30 s resend cooldown; 5 requests per identifier per
  hour; 30 per client IP per hour; 10 failed verifications per identifier per hour. Exceeding
  one returns `429` with `Retry-After`. Identifiers and IPs are stored only as keyed hashes.

## Tokens and sessions

| Token | Form | Lifetime | Storage on the server |
|---|---|---|---|
| Access | JWT, HS256, `iss`, `aud`, `typ`, `sub`, `sid`, `iat`, `exp`, `auth_time`, `jti` | 15 min | not stored; the `sid` session row is checked on every request |
| Refresh | 256-bit random (`secrets.token_urlsafe(32)`) | 60 days | `HMAC(pepper, token)` only |

- **Rotation:** every refresh spends the presented refresh token and issues a new pair.
- **Reuse detection:** presenting a spent refresh token revokes the whole session (both the
  attacker's and the victim's copies stop working) and is audit-logged as
  `auth.refresh_token_reuse`. The client is told `refresh_token_reused`.
- **Revocation:** a revoked or expired session makes its access tokens fail immediately,
  because every authenticated request checks the session row, not just the JWT signature.
- **Logout** revokes the current session. `GET /devices` lists sessions,
  `DELETE /devices/{id}` revokes one, `POST /devices/revoke-others` keeps only the current one.
- **Key rotation:** deploy a new `MEALTH_AUTH_TOKEN_SECRET` and keep the old one in
  `MEALTH_AUTH_TOKEN_PREVIOUS_SECRET` for one access-token lifetime.

## Account recovery

For someone who lost access to their phone number or email: `POST /users/me/recovery-codes`
(only within 15 minutes of a sign-in) returns one-time recovery codes once; only their keyed
hashes are stored. `POST /auth/recovery {identifier, recovery_code, device}` signs in, spends
the code and revokes every other session of the account. Attempts are rate-limited.

## Android

- **Session storage:** `EncryptedSessionStore` keeps the token pair in one file in no-backup
  storage, encrypted with AES-256-GCM by `KeystoreSecretCipher` (key in the Android Keystore).
  Nothing is in SharedPreferences or DataStore in plaintext. `toString()` of token holders is
  redacted. A file that cannot be decrypted is deleted and the user signs in again
  (`SignOutReason.StorageUnavailable`).
- **Session restoration:** at launch the store decrypts the file; `MainViewModel` shows the
  signed-in app or the sign-in flow.
- **Refresh:** `AuthInterceptor` adds the bearer token; on a `401`, `TokenAuthenticator` asks
  `TokenRefresher`, which is serialised so concurrent `401`s spend the refresh token once and
  later callers reuse the new token. A rejected refresh ends the session (expired / revoked);
  a network failure keeps it.
- **Logout:** calls the API when reachable and always clears the tokens and destroys the
  encrypted database and its key (`SessionTerminator`).

## Local database encryption

Room does **not** encrypt anything by itself. The local database is encrypted by
**SQLCipher** (`net.zetetic:sqlcipher-android`), plugged into Room through
`SupportOpenHelperFactory`. Every page, including the header, is encrypted.

Key lifecycle (`DatabaseKeyManager`):

1. **Creation:** on first open, 32 random bytes from `SecureRandom` become the passphrase.
2. **Protection:** the passphrase is stored only wrapped by the Keystore AES-GCM key, in
   no-backup storage (`mealth-db.key`); it is never written in plaintext and never backed up.
3. **Use:** unwrapped in memory when the database opens.
4. **Invalidation recovery:** if unwrapping fails (Keystore key lost after a restore or a
   lock-screen reset, corrupted file), the database and the wrapped key are deleted and a new
   key is created. This is safe because the database is a cache of server data.
5. **Destruction:** sign-out, session expiry and revocation delete the database and the key.
6. **Migrations:** schema version 2 adds `cached_families` (auto-migration from 1). The M0
   database was an unencrypted `mealth.db` holding only sync bookkeeping; it is deleted on
   first open and the encrypted `mealth-secure.db` is created. No plaintext data is migrated.
