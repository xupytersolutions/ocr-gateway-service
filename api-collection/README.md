# API Collection

Bruno collection for OCR Gateway Service (platform foundation, XUP-177).

## Flows

1. `admin-auth/bootstrap` (once, `BOOTSTRAP_TOKEN` from env) → captures `csrfToken`
2. `admin-auth/login` → `admin-auth/me` (session cookie set by Bruno) → `admin-auth/logout`
3. `admin-applications/create` → captures `applicationId`; `list` demonstrates shared pagination/search/sort
4. `admin-keys/create` → captures `apiKeyId` and one-time `appKey` (`data.key`); `rotate` refreshes both
5. `ocr-requests/create` / `get` with Bearer `{{appKey}}`; re-posting the same
   `idempotency_key` returns the original request (same key + different content
   returns 409 `IDEMPOTENCY_CONFLICT`); identical content without a key is
   content-hash deduped
6. `ocr-requests/create-async-webhook` demonstrates async mode, `language_hint`
   and a signed `webhook_url`; verify deliveries per
   `docs/modules/ocr/webhooks.md`
7. `admin-config/list` / `upsert` for runtime config (CSRF header required)
8. `admin-overview/service-overview` and `application-overview` show service and
   per-application analytics (admin session, optional `from`/`to` UTC window)
9. `health/health`, `health/ready`, and `meta/root` cover unauthenticated service metadata

Admin requests need the `X-CSRF-Token: {{csrfToken}}` header (from login/bootstrap
response `data.csrfToken`). List endpoints use the shared
`skip/limit/page/size/search/filter/sort` contract and return
`meta.total/skip/limit` plus trace IDs. Secrets come from `process.env` — copy
`.env.example` to `.env` next to this folder (or export in your shell) before
running `bru run`.
