# Users, authentication, and onboarding

This is the implemented architecture for the issue #6 test MVP. It covers the
FastAPI backend and sibling React Native/Expo application. Keep this reference in
sync with account, permission, session, onboarding, and preference changes.

## Responsibilities and entry points

| Layer | Source | Responsibility |
| --- | --- | --- |
| HTTP | [auth router](../../app/routers/auth.py) | Request/response mapping, browser origin/CSRF checks, refresh cookies |
| Domain | [auth service](../../app/auth/service.py) | Registration, password verification/upgrade, session creation/rotation/revocation, preference updates; owns commits |
| Rate limits | [throttle service](../../app/auth/throttle.py) | PostgreSQL advisory locks and shared attempt windows |
| Security | [security helpers](../../app/core/security.py), [dependencies](../../app/core/dependencies.py) | Password hashing, JWT claims, session/account checks, administrator enforcement |
| Persistence | [users](../../app/models/user.py), [auth records](../../app/models/auth.py) | Local UUID identity, account preference, session history |
| Mobile state | [session controller](https://github.com/cdeide/diamond-metrics-mobile/blob/main/src/services/auth-session.js) | Startup decisions, renewal, preference precedence, logout, stale-response suppression |
| Platform boundary | [platform adapters](https://github.com/cdeide/diamond-metrics-mobile/blob/main/src/services/auth-platform.js) | Axios transport, SecureStore/AsyncStorage, cookies, browser locks/broadcasts |
| React integration | [auth context](https://github.com/cdeide/diamond-metrics-mobile/blob/main/src/auth/auth-context.js), [auth screen](https://github.com/cdeide/diamond-metrics-mobile/blob/main/src/screens/auth-screen.js) | Subscribe to state, compose setup/welcome/forms; existing tabs remain the main application |

Routes do not fetch MLB data. Favorite-team selection uses the existing persisted
team list and local team UUIDs. Public baseball reads remain available to guests.
`NavigationContainer` lives in the mobile app root. Home/Search/Profile route names
and their baseball detail parameters are unchanged.

## Data model and ownership

```mermaid
%%{init: {"theme": "base", "themeVariables": {"primaryColor": "#1f2937", "primaryTextColor": "#f8fafc", "primaryBorderColor": "#64748b", "attributeBackgroundColorOdd": "#273449", "attributeBackgroundColorEven": "#334155"}}}%%
erDiagram
    USERS }o--o| TEAMS : favorite_team
    USERS ||--o{ USER_FAVORITE_PLAYERS : selects
    PLAYERS ||--o{ USER_FAVORITE_PLAYERS : appears_in
    USERS ||--o{ AUTH_SESSIONS : owns
    AUTH_SESSIONS ||--o{ AUTH_REFRESH_TOKENS : retains
    USERS {
        uuid id PK
        string email
        string username
        string hashed_password
        boolean is_active
        boolean is_admin
        uuid favorite_team_id FK
    }
    AUTH_SESSIONS {
        uuid id PK
        uuid user_id FK
        string client_type
        timestamp created_at
        timestamp expires_at
        timestamp revoked_at
    }
    AUTH_REFRESH_TOKENS {
        string token_hash PK
        uuid session_id FK
        timestamp created_at
        timestamp consumed_at
    }
    AUTH_THROTTLES {
        string key PK
        timestamp window_start
        integer attempts
    }
```

`users.id` is the account identity. Provider IDs never become account or favorite-team
identities. Email/username uniqueness uses PostgreSQL indexes on `lower(btrim(...))`.
New identities are stripped and lowercased; existing display values are preserved.
Login performs the same normalized lookup. Ambiguous legacy identities fail login
rather than choosing an arbitrary account.

`favorite_team_id` is nullable, references `teams.id`, and becomes null if that team
is deleted. There is one favorite team per account. Appearance is deliberately not
stored in PostgreSQL. No anonymous server accounts are created for guests.

Sessions belong to one user and one transport (`native` or `browser`). They expire
30 days after login, even if refreshed repeatedly. Each refresh record stores a
SHA-256 hash of a random 48-byte token, never the raw token. Retain consumed records
until the owning session expires so reuse remains detectable. Session deletion
cascades to refresh history; user deletion cascades to sessions.

## Authentication lifecycle

New passwords use Argon2id through `pwdlib`. Existing bcrypt hashes are verified
and replaced with Argon2 after a successful login. New passwords require 15–128
characters, allow spaces, and are never stripped or truncated by application code.
New usernames allow 3–30 ASCII letters, digits, periods, or underscores. Signup
accepts email, username, password, an optional favorite-team UUID, and optional player picks; unknown
fields, including administrator flags, are rejected.

Access tokens are HS256 JWTs signed with `SECRET_KEY`, with `sub` (user UUID),
`sid` (session UUID), `iat`, `exp`, and `type=access`. Default lifetime is 15 minutes.
Every protected request validates the signature/required claims, session ownership,
revocation and absolute expiry, and the current user's active status. Thus logout
invalidates outstanding access tokens immediately on subsequent requests.

### Native login and renewal

```mermaid
sequenceDiagram
    participant App
    participant SecureStore
    participant API
    participant DB as PostgreSQL
    App->>API: POST /auth/login (username/email + password)
    API->>DB: Check limits, verify user, create session and token hash
    API-->>App: Access JWT + refresh token + expiries
    App->>SecureStore: Store refresh token
    App->>API: GET /auth/me (Bearer JWT)
    API->>DB: Validate session and active user
    API-->>App: Account profile
    Note over App: Restart or access expiry
    App->>SecureStore: Read refresh token
    App->>API: POST /auth/refresh
    API->>DB: Lock session, consume old token, persist replacement hash
    API-->>App: New access JWT + rotated refresh token
    App->>SecureStore: Replace refresh token
```

The server locks the session row before reading mutable refresh-token state.
Consumption and replacement commit together. Reusing a consumed token revokes the
entire affected session; another device's session survives. Requests presenting a
token through the wrong transport are rejected without revoking its rightful session.
The same lock serializes refresh and logout. Repeated logout, including with an
unknown token, returns success. Inactive users cannot log in or refresh.

### Browser sessions

```mermaid
sequenceDiagram
    participant TabA
    participant Locks as Browser Web Locks
    participant API
    participant Cookie as HttpOnly cookie jar
    TabA->>Locks: Acquire diamond-metrics-auth lock
    TabA->>API: POST /auth/browser/login + Origin + X-Diamond-CSRF
    API-->>Cookie: Set dm_refresh
    API-->>TabA: Access JWT and expiries (no refresh token)
    TabA->>Locks: Release
    Note over TabA: Reload or access expiry
    TabA->>Locks: Acquire shared lock
    TabA->>API: POST /auth/browser/refresh (browser attaches cookie)
    API-->>Cookie: Replace dm_refresh
    API-->>TabA: New access JWT and expiries
    TabA->>Locks: Release
```

The host-only cookie has `Path=/auth/browser`, `HttpOnly`, `SameSite=Lax`, and
`Secure` by default. Its remaining lifetime matches the absolute session expiry.
Browser responses never serialize the refresh token; JavaScript keeps only the
access JWT in memory. Authentication responses carrying tokens use `Cache-Control:
no-store`. Login replaces/revokes the previous cookie session after credentials
are successfully verified.

All three browser routes require an exact `Origin` in `AUTH_BROWSER_ORIGINS` plus
`X-Diamond-CSRF: 1`. Credentialed requests and the custom header require CORS
preflight; the broad development CORS regex does **not** bypass the route's origin
check. These browser sessions assume the frontend and API are deployed under the
same site. Do not loosen cookies for unrelated cross-site hosting without revisiting
this design.

Web Locks serialize login, refresh, and logout across tabs on the frontend origin.
Each queued refresh uses the current cookie, so a second tab does not reuse a stale
token. BroadcastChannel notifies other tabs about login/logout without broadcasting
tokens. A shared, non-secret session revision also guards protected requests and
logout, including when a suspended tab misses a broadcast. An old request cannot
refresh with another account's cookie and replay a preference change against it.
Persistent browser authentication requires a secure context (HTTPS or
localhost), Web Locks, and a modern browser. Unsupported contexts allow onboarding
and remembered guest access, using the separate `@diamond-metrics/guest-preferences-v1`
key and an in-process queue. They do not subscribe to account broadcasts or mutate
account storage/cookies. Sign-in and signup fail with an actionable error before
any authentication request; upgrading to a supported browser uses the normal
account preferences key again.

The native adapter serializes session mutations in process; both platforms share
one refresh promise per controller. A protected request retries at most once after
401. Account generations prevent an old profile response from restoring a user
after logout or a different login.

## App startup, onboarding, and preferences

```mermaid
stateDiagram-v2
    [*] --> Restoring
    Restoring --> Onboarding: no completed local setup
    Restoring --> Guest: remembered guest
    Restoring --> SignedOut: no valid account session
    Restoring --> SignedIn: refresh and profile succeed
    Restoring --> RestoreError: network or storage failure
    RestoreError --> Restoring: retry
    RestoreError --> Guest: explicit guest access
    Onboarding --> SignedIn: signup or existing-account login
    Onboarding --> Guest: continue as guest
    Guest --> SignedOut: open account options
    SignedOut --> SignedIn: login or signup
    SignedOut --> Guest: continue as guest
    SignedIn --> SignedOut: logout or rejected session
```

On cold launch the mobile app draws the Diamond Metrics logo over 1.35 seconds on charcoal and holds the completed mark for at least one more second while the session restores. When a saved favorite team resolves, the splash uses its secondary color on the logo. The splash allows up to 600 extra milliseconds for a pending team lookup before handing off. The animated handoff takes 700 milliseconds. The logo moves above the onboarding form or into the Home header as the destination appears. Reduce Motion uses a static logo and a crossfade. Returning from the background keeps the current screen.

During signup development, a full reload of the native development build (including Expo Go) opens team selection on every launch. The replay keeps saved guest choices available for editing. Finishing setup still opens the app for that run. Web and release builds use the startup rules above.

First-time setup proceeds through team selection, favorite players, appearance, then account creation. The team carousel opens on the first team with no favorite on a fresh setup. Swiping only browses. Tapping a logo selects that team, displays its name, and applies its secondary color to the accent and Diamond Metrics logo. Continue is enabled after a team is selected. No favorite team clears the choice, restores the default accent, and advances to league-wide player suggestions.
All three preference steps can be skipped; an existing-account sign-in shortcut is
available throughout. Account setup offers Continue as guest below Create account
and a header chevron back to appearance. On shorter screens, the form scrolls
inside the card below the header. The native operating-system launch screen is separate from
this application flow. Subsequent signed-out launches show the welcome choices.

AsyncStorage key `@diamond-metrics/auth-preferences-v1` stores only setup completion,
setup stage, guest favorite-team UUID, guest player picks (local UUID, display name and selection source), mode, session revision, and pending-logout flag. Interrupted
preference steps resume; credentials and password drafts are not persisted there.
Appearance defaults to System and follows the device’s light or dark setting. The theme provider restores an explicit choice from `@diamond-metrics/theme-mode` on later launches.
Native refresh tokens use SecureStore key `diamond-metrics-refresh-v1`. If the
installation marker is absent, leftover native secure storage is cleared before
setup; this avoids restoring Keychain data left behind by an iOS reinstall.

| Action | Favorite team | Appearance |
| --- | --- | --- |
| Guest setup/edit | Stored only on this device | Stored only on this device |
| New account signup | Copy guest selection into account | Keep device setting |
| Existing account login | Account value wins, including null | Keep device setting |
| Signed-in Profile edit | Save through authenticated preferences API | Keep device setting |
| Logout | Clear account UI; retain separate guest value | Keep device setting |

The saved favorite team's secondary color drives the app accent for signed-in
users and guests, with contrast adjustments for light and dark appearance.
Diamond Metrics purple is the fallback when no team color is available. Favorite
selection does not change Home ordering or content. Username
and email are read-only in Profile. Team-list failure offers retry and does not
block skipping setup. Signup and login are separate requests: if the account is
created but login fails, the form switches to sign-in and reports that creation
succeeded instead of submitting registration again.

Transient refresh/network failures (including issuance throttling) preserve credentials
and offer retry or explicit guest access. A missing native SecureStore token returns
to sign-in without sending an invalid refresh request; a storage read failure remains
retryable. Browser sessions still refresh with a null JavaScript credential because
the browser owns the HttpOnly cookie. A rejected session clears local account credentials. Logout clears
account UI immediately, records pending revocation, and attempts server logout.
While offline, the latest native refresh token or browser cookie remains solely
to complete revocation. Startup/login must finish pending revocation before
restoring another account; guest browsing remains available. Remote credentials
cannot be revoked until the server is reachable, so the UI says when completion
is pending. Account sessions also expire absolutely after 30 days.

### Favorite-player recommendations and storage

The player picker offers up to three current roster members from the selected team,
then up to six from other teams. With no team preference, all six suggestions are
league-wide. The [editorial list](../../app/search/player_picker.py) ranks recognizable
names first and fills remaining slots from the persisted roster in surname order.
Review the list each season. Player-only name search also covers retained players
off the current roster and supports common accented names. Search, team changes,
back navigation, and app restarts preserve explicit selections. A failed request
offers retry and leaves the selected players and the next step available.

Signup accepts `favorite_players` entries such as
`{"player_id":"11111111-1111-4111-8111-111111111111","source":"search"}`.
Allowed sources are `team`, `league`, and `search`. Registration validates each
local player UUID and commits the account and picks together. Unknown players,
duplicate picks, and invalid sources return 422. Existing clients can omit the
field. Profiles return `favorite_player_ids`, including an empty list for existing
accounts. Signing in loads the account's picks independently of the guest draft.

Revision `7c924bb1ad20` follows `f306cd5421ab`. The composite primary key on
`user_favorite_players(user_id, player_id)` enforces one pick per account and player.
Each row records its selection source and creation timestamp. A player index
supports reverse lookups. Trades preserve the relationship. Deleting an account
or player cascades to its favorites. Downgrading this revision drops saved player
picks while preserving accounts and teams. Apply the migration before serving the
new API, then release the client.

### Recommendation plan

1. Launch with editor-selected names and retain this fallback for small fan groups.
2. Once enough accounts have picked players, rank team candidates by the share of
   that team's fans who have saved each player. Use distinct accounts league-wide
   for the league section. Evaluate search-origin favorites separately because
   featured cards receive more exposure.
3. Trial one breakout slot for players gaining new fans over the past two weeks
   compared with the preceding two. Use minimum counts so a single pick cannot
   dominate a quiet team.
4. Once overlapping selections are common enough, evaluate post-signup suggestions
   based on players frequently picked together. Keep cards stable during signup.
   Seasonal player updates are separate future work.

## HTTP contract

Consult `/openapi.json` or `/docs` on the running API for generated schemas.
All example credentials and IDs below are placeholders, not provisioned accounts.

| Route | Input | Success |
| --- | --- | --- |
| `POST /auth/register` | JSON `username`, `email`, `password`, optional nullable `favorite_team_id`, optional `favorite_players` array | 200 `UserResponse` |
| `GET /players/recommendations` | Optional local `team_id` | 200 grouped `team` and `league` player cards |
| `GET /players/search` | Player name fragment `q` (1–120 characters) | 200 up to 24 player cards |
| `POST /auth/login` | Form-encoded `username` (username or email), `password` | 200 native token response |
| `POST /auth/refresh` | JSON `refresh_token` | 200 native token response |
| `POST /auth/logout` | JSON `refresh_token` | 204, no body |
| `POST /auth/browser/login` | Same login form, required origin/CSRF headers | 200 browser token response + cookie |
| `POST /auth/browser/refresh` | Cookie, required origin/CSRF headers; no JSON body | 200 browser token response + replacement cookie |
| `POST /auth/browser/logout` | Cookie and required origin/CSRF headers | 204 + cookie removal |
| `GET /auth/me` | Bearer access JWT | 200 `UserResponse` |
| `PATCH /auth/me/preferences` | Bearer access JWT, JSON `favorite_team_id` (required, nullable) | 200 updated `UserResponse` |

Registration example:

```json
{"username":"baseball_fan","email":"fan@example.com","password":"a sample long passphrase","favorite_team_id":null}
```

User response:

```json
{"id":"11111111-1111-4111-8111-111111111111","username":"baseball_fan","email":"fan@example.com","is_active":true,"favorite_team_id":null,"favorite_player_ids":[]}
```

Native token response (browser omits `refresh_token` entirely):

```json
{"access_token":"<signed-access-jwt>","token_type":"bearer","expires_in":900,"session_expires_at":"2026-12-01T00:00:00Z","refresh_token":"<opaque-refresh-token>"}
```

Send login as `application/x-www-form-urlencoded`, for example
`username=fan%40example.com&password=<url-encoded-password>`. The mobile Axios
adapter overrides its usual JSON content type for these requests.

Errors use FastAPI's `detail` envelope: 400 for conflicting registration identity,
401 for invalid credentials/session, 403 for insufficient administrator permission
or rejected browser origin/header, 422 for input validation or unknown favorite
team, and 429 with `Retry-After` seconds for throttling. Password, token, and
administrator fields are absent from user responses. Client forms display validation
messages without exposing internal stack traces.

### Authorization boundaries

| Capability | Guest | Active account | Administrator |
| --- | --- | --- | --- |
| Read teams, players, statistics, games, search | Yes | Yes | Yes |
| Read own account/change own favorite team | No | Yes | Yes |
| Create teams/players; create/update batting/pitching stats | No | No | Yes |

Public registration cannot set `is_admin`. Every existing account migrates to
`is_admin=false`. There is no public role-management endpoint. Credentials for an
inactive account grant no protected access, even if its previous token is unexpired.

## Configuration and deployment

Environment names map to [Settings](../../app/core/config.py):

| Variable | Default | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | Required | PostgreSQL application database |
| `SECRET_KEY` | Required | Private JWT signing key; rotating it invalidates access JWTs |
| `AUTH_ACCESS_MINUTES` | `15` | Access JWT lifetime |
| `AUTH_SESSION_DAYS` | `30` | Absolute refresh-session lifetime |
| `AUTH_LOGIN_IDENTIFIER_LIMIT` | `10` | Successful and failed logins per normalized identifier/15 minutes |
| `AUTH_LOGIN_IP_LIMIT` | `100` | Successful and failed logins per client IP/15 minutes |
| `AUTH_REGISTER_IP_LIMIT` | `10` | Registration attempts per client IP/hour |
| `AUTH_LOGIN_ACCOUNT_LIMIT` | `20` | Successful logins per local account UUID/hour, shared across aliases and transports |
| `AUTH_REFRESH_ACCOUNT_LIMIT` | `120` | Successful rotations per account/hour, shared across sessions and transports |
| `AUTH_REFRESH_SESSION_LIMIT` | `60` | Successful rotations per session/hour |
| `AUTH_REFRESH_IP_LIMIT` | `600` | Successful rotations per client IP/hour |
| `AUTH_BROWSER_ORIGINS` | JSON list of localhost:8081 and 127.0.0.1:8081 HTTP origins | Exact browser-auth origin allowlist and CORS origins |
| `AUTH_COOKIE_SECURE` | `true` | Require HTTPS for refresh cookie; set false only for explicit local HTTP testing |
| `EXPO_PUBLIC_API_URL` | Mobile default `http://localhost:8000` | Mobile API destination; never put secrets in Expo public variables |

For browser development use `localhost` consistently for frontend and API, or use
`127.0.0.1` consistently; mixing them breaks same-site cookies. Add an alternate
frontend port to `AUTH_BROWSER_ORIGINS` explicitly. Example process configuration:

```powershell
$env:AUTH_BROWSER_ORIGINS='["http://localhost:8081"]'
$env:AUTH_COOKIE_SECURE='false' # local HTTP development only
venv/Scripts/python.exe -m uvicorn app.main:app --reload
```

Deployed browser traffic must use HTTPS and secure cookies. Native clients also
require HTTPS outside local development. Store `SECRET_KEY` outside source control.
Rate limiting uses `request.client.host`; configure trusted reverse proxies in the
ASGI deployment explicitly, never trust arbitrary forwarded headers from clients.
Do not log request bodies, authorization headers, refresh cookies, passwords, or
raw tokens. Operational diagnostics should use status, route, and non-secret IDs.

Throttling uses fixed windows starting with the first attempt. Advisory locks are
acquired in deterministic order to serialize concurrent workers without deadlock.
Successful login counts toward identifier/IP limits and a separate account issuance
limit; it never resets existing windows. Rotation limits count only successful
issuance, after session, transport, active-user, and replay validation. Counter
increments commit in the same transaction as session/token creation. A 429 rolls
back without consuming the refresh token or replacing the browser cookie, so the
same credential can be retried after `Retry-After`. Replay still revokes the session
even when its issuance quota is exhausted, and logout is never issuance-throttled.
These limits bound issuance rate; expired-record cleanup remains necessary. Validated
registration attempts count even if identity/team validation later fails. Window
keys hash the category plus identifier/IP; they are not raw identifiers, but these
hashes should still be treated as potentially identifying operational data.

## Migration and operations

Revision `f306cd5421ab` follows `e295bc4310fa`. It adds role/preference fields, normalized
unique indexes, and auth tables. It checks for normalized duplicate usernames/emails
first and reports conflicting local UUIDs. Resolve those identities explicitly and
retry; no accounts are merged/deleted. Existing hashes and IDs remain unchanged.
Old JWTs used usernames as subjects and lack session IDs; users must sign in once
after rollout. Existing registration/login paths remain, with the documented new
validation and additive response fields.

Apply with the repository's Python 3.11 virtual environment after reviewing the
configured target and taking the environment's normal database backup:

```powershell
venv/Scripts/python.exe -m pip install -r requirements-dev.txt
venv/Scripts/python.exe -m alembic upgrade head
```

`alembic.ini` contains its own connection URL. Setting `DATABASE_URL` alone does
not redirect Alembic. The migration tests supply a connection explicitly and use
a private schema on the disposable database; they do not migrate the running app.
Downgrading removes preferences, roles, and auth sessions but retains user accounts;
it is not a way to preserve active sessions across rollback.

[Operator CLI](../../app/manage_users.py) commands preview changes unless `--apply`
is present. They use the application's `DATABASE_URL`, so verify that target first.
Replace the example UUID with the intended existing user's local UUID:

```powershell
venv/Scripts/python.exe -m app.manage_users set-admin 11111111-1111-4111-8111-111111111111 --enabled
venv/Scripts/python.exe -m app.manage_users set-admin 11111111-1111-4111-8111-111111111111 --enabled --apply
venv/Scripts/python.exe -m app.manage_users set-admin 11111111-1111-4111-8111-111111111111 --no-enabled --apply
venv/Scripts/python.exe -m app.manage_users cleanup
venv/Scripts/python.exe -m app.manage_users cleanup --apply
```

Cleanup removes absolutely expired sessions (cascading refresh history) and throttle
windows older than one hour. Schedule daily in a deployed environment. Do not prune
consumed tokens from still-live sessions; that destroys reuse detection. No cleanup
job is installed automatically by this feature.

| Symptom | Investigate |
| --- | --- |
| Missing users/auth column or table | Apply the migration to the correct database |
| Browser login/refresh 403 | Exact Origin, `X-Diamond-CSRF`, allowlist and preflight |
| Browser login works but reload fails | Cookie acceptance, Secure flag, consistent hostname/site, storage access |
| Browser says Web Locks unavailable | Guest browsing remains available; use HTTPS/localhost and a supported browser to sign in |
| Session ends after refresh replay | Ensure clients serialize rotation and persist replacement tokens |
| 429 | Wait for `Retry-After`; inspect identifier/account/session/IP limits and proxy configuration |
| Ordinary user receives 403 on shared-data writes | Expected; grant only intended operators administrator status |
| Account created but automatic sign-in failed | Use sign-in; do not create the same account again |

## Verification and acceptance

Follow [API verification](../../.agents/skills/diamond-api-verify/SKILL.md) and
[mobile verification](https://github.com/cdeide/diamond-metrics-mobile/blob/main/.agents/skills/diamond-mobile-verify/SKILL.md).
API fixture/unit checks include `tests.test_auth`; full checks also run HTTP persistence
and actual Alembic upgrade/downgrade/preflight tests. Use only the explicitly disposable
PostgreSQL target described in the skill.

```powershell
venv/Scripts/python.exe scripts/check.py
venv/Scripts/python.exe scripts/check.py --full
```

In mobile, use Node 22.13+ in the Node 22 series and the committed npm lockfile:

```text
npm run check
npx expo export --platform ios --output-dir .expo/verify-ios
npx expo export --platform android --output-dir .expo/verify-android
```

| Acceptance criterion | Automated boundary | Manual exercise |
| --- | --- | --- |
| Sign-in/signup welcome | Auth HTTP tests and session controller tests | Signed-out welcome, keyboard/autofill, invalid input, retry |
| Unique first-time preferences | Draft, guest and preference-precedence tests | Fresh storage: team → players → appearance → account; skip/back/reopen; existing-user shortcut |
| Modern authentication | Hash upgrade, expiry, rotation/replay, revocation, CSRF, throttling, permissions tests | Native reopen; browser reload/two tabs; transient outage; logout |
| Account Profile | Protected preferences and stale-response tests | Username/email, set/clear team, logout, second device/account isolation |
| Appearance remains local | Existing theme provider plus preference ownership tests | Dark/light/system and a second device with a different appearance |

Inspect narrow/wide screens, loading/error/empty team states, theme variants, and
accessibility labels/touch targets. Bundle success establishes compilation, not
real-device behavior. Report physical-device and cross-device limitations explicitly.

## MVP limits and follow-up work

Email verification, password recovery, social login, MFA, account deletion,
username/email editing, and personalized Home content are deferred. Email ownership
is not verified and there is no self-service recovery; this is a testing MVP rather
than a public-launch-complete account system. No administrative UI or deployment
automation is included. A lost native refresh response may force reauthentication
because token reuse detection is intentionally strict. No cross-site cookie fallback
or localStorage token persistence is provided.
