# Plan: bearer tokens in `localStorage` -> HttpOnly cookies (not yet adopted)

Today the frontend keeps the bearer token in `localStorage` (readable by any script on the page, so an XSS bug would leak it).
This plan is **documentation only**; cookie authentication is not enabled in this release.

1. **Backend login/logout** set and clear a cookie: `HttpOnly; Secure; SameSite=Lax` (or `Strict`), `Path=/`, `Max-Age` equal to the token TTL. The token value is unchanged, so the existing `auth_sessions` table (hashed, expiring, revocable) is reused.
2. **`get_current_identity`** reads the cookie first and the `Authorization` header second (keep the header for tests and API clients during the transition).
3. **CSRF protection** (required once cookies carry credentials): double-submit token. Issue a random `csrf_token` (readable cookie, `SameSite=Lax`), require it in an `X-CSRF-Token` header on every POST/PATCH/PUT/DELETE, compare in constant time, and keep `Origin` checking.
4. **CORS**: keep `allow_credentials=True` but set `MEDIKIOSK_CORS_ORIGINS` to the exact production origin(s); never `*`.
5. **Frontend**: remove `saveSession`/`getAccessToken` token storage in `src/api/client.js`, send `credentials: "include"`, attach the CSRF header, keep only non-secret identity info in memory.
6. **Serve frontend and API from the same site** (or a shared parent domain) so `SameSite` cookies work; use HTTPS everywhere.
7. **Tests to add first**: login sets the cookie flags; missing/mismatched CSRF header -> 403; logout clears the cookie and revokes the row; expired cookie -> 401; restart recovery.
