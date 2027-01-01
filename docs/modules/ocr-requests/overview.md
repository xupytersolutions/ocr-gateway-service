---
title: OCR requests API overview
created: 2027-01-01
created_by: agent
updated: 2027-01-01
updated_by: agent
---

# OCR requests API

The OCR request module is the data-plane entry point for submitting documents
and reading results. Processing details, provider selection, layout, tables,
and language behavior are documented in
[`../ocr/overview.md`](../ocr/overview.md).

## Endpoints

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| POST | `/api/v1/ocr/requests` | API key | Submit base64 or URL content as JSON |
| POST | `/api/v1/ocr/requests/upload` | API key | Submit a multipart file |
| GET | `/api/v1/ocr/requests/{request_id}` | API key | Fetch a request and projected result |

API-key requests use `Authorization: Bearer <api-key>`. The key's application
owns the request; keys cannot read another application's requests.

## Submission fields

JSON submissions support:

- `source_type`: `base64` or `url`
- `content_base64` / `source_url`
- `filename`
- `idempotency_key`
- `webhook_url`
- `mode`: `sync` or `async`
- `profile`: `auto` or `none`
- `language_hint`
- `response_format`: `full`, `text`, `markdown`, or `lines`

Multipart upload exposes the same processing options as form fields and reads
the file part named `file`.

## Response contract

Success responses use the shared envelope with trace IDs in `meta`. The request
object is in `data` and includes `id`, `status`, `mode`, `application_id`,
`filename`, `error`, and `result`.

Submission-specific replay state is returned in `data`:

- `idempotent: true` when an existing request was replayed.
- `deduped_by: "content_hash"` when content-hash deduplication matched.
- `async_converted: true` when a sync request timed out but a webhook allows
  asynchronous completion.

`GET` supports `?format=full|text|markdown|lines` and projects the stored
canonical result without rerunning OCR.

## Idempotency and sync behavior

- `(application_id, idempotency_key)` is the hard unique boundary.
- Reusing an idempotency key with different content returns 409
  `IDEMPOTENCY_CONFLICT`.
- Identical active content without a key may collapse by SHA-256 hash and
  processing signature.
- Sync requests wait for the worker until `SYNC_TIMEOUT_SECONDS`.
- A sync timeout with `webhook_url` returns the queued request with
  `data.async_converted=true`; without a webhook it returns 504 `OCR_TIMEOUT`.
- Async requests return immediately with status `queued`; terminal completion is
  delivered by webhook when configured.

## Errors

Stable error codes include `UNAUTHORIZED`, `FORBIDDEN`,
`DOCUMENT_TOO_LARGE`, `TOO_MANY_PAGES`, `UNSUPPORTED_FORMAT`,
`INVALID_DOCUMENT`, `UNSUPPORTED_LANGUAGE`, `UNSAFE_URL`,
`URL_RESOLUTION_FAILED`, `URL_FETCH_FAILED`, `IDEMPOTENCY_CONFLICT`,
`OCR_TIMEOUT`, `PROVIDER_ERROR`, and `RATE_LIMITED`.

There is no admin/OCR request list endpoint yet. When one is added, it must use
the shared `PageParams` contract and return `meta.total/skip/limit` like the
admin application and key lists.
