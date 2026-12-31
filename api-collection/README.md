# API Collection

Bruno collection for OCR Gateway Service (platform foundation, XUP-177).

## Flows

1. `admin-auth/bootstrap` (once, `BOOTSTRAP_TOKEN` from env) → captures `csrfToken`
2. `admin-auth/login` → `admin-auth/me` (session cookie set by Bruno) → `admin-auth/logout`
3. `admin-applications/create` → captures `applicationId`
4. `admin-keys/create` → captures `apiKeyId` and one-time `appKey` (`data.key`); `rotate` refreshes both
5. `ocr-requests/create` / `get` with Bearer `{{appKey}}`; re-posting the same
   `idempotency_key` returns the original request (same key + different content
   returns 409 `IDEMPOTENCY_CONFLICT`); identical content without a key is
   content-hash deduped
6. `ocr-requests/create-async-webhook` demonstrates async mode, `language_hint`
   and a signed `webhook_url`; verify deliveries per
   `docs/modules/ocr/webhooks.md`
7. `admin-config/list` / `upsert` for runtime config (CSRF header required)

Admin mutations need the `X-CSRF-Token: {{csrfToken}}` header (from login/bootstrap
response `meta.csrfToken`). Secrets come from `process.env` — copy `.env.example`
to `.env` next to this folder (or export in your shell) before running `bru run`.
