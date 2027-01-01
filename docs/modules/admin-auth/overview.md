---
title: Admin auth module overview
created: 2027-01-01
created_by: agent
updated: 2027-01-01
updated_by: agent
---

# Admin auth

Cookie-session authentication for the internal administration console. This
service keeps the existing server-side session + CSRF model; it does not use
bearer JWTs for admin access.

## Endpoints

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| POST | `/api/v1/admin/auth/bootstrap` | Bootstrap token | Create the first admin and start a session |
| POST | `/api/v1/admin/auth/login` | Email + password | Start a new admin session |
| POST | `/api/v1/admin/auth/logout` | Session + CSRF | Revoke the current session |
| GET | `/api/v1/admin/auth/me` | Session | Return the current admin and session CSRF token |

Bootstrap requires `BOOTSTRAP_TOKEN` in the request body and succeeds only when
no admin exists. Passwords are hashed with Argon2; session tokens and API keys
are stored only as SHA-256 hashes.

## Cookies and CSRF

- `ogs_admin_session` is the HttpOnly session cookie.
- `ogs_csrf` is the readable CSRF cookie.
- Mutating admin requests send `X-CSRF-Token`.
- The token must match the active session token.
- The `Origin` header, when present, must be a configured CORS origin or the
  same origin as the request. Missing `Origin` is allowed for non-browser
  clients.
- `CSRF_ENABLED=false` disables the CSRF check for local/test automation only.

Bootstrap, login, and `me` return the token in `data.csrfToken`; it is not
placed in response metadata.

## Response contract

Success responses use the shared envelope:

```json
{
  "data": { "id": "...", "email": "admin@example.com", "csrfToken": "..." },
  "meta": { "requestId": "...", "correlationId": "..." }
}
```

Common errors:

- `INVALID_CREDENTIALS` (401)
- `UNAUTHORIZED` (401)
- `CSRF_INVALID` (403)
- `AUTH_CONFLICT` (409)

All error bodies use `data.errors[]`, `status`, and trace IDs in `meta`.
