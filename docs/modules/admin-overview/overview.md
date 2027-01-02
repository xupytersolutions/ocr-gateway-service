---
title: Admin overview module overview
created: 2027-01-02
created_by: agent
updated: 2027-01-02
updated_by: agent
---

# Admin overview analytics

Read-only admin analytics for service-wide and per-application operational
health. Both endpoints require an admin session and use the standard
`{data, meta}` envelope.

## Endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/v1/admin/overview` | Service totals, per-application breakdown, and backlog details |
| GET | `/api/v1/admin/overview/applications/{application_id}` | Totals and details scoped to one application |

Query parameters:

- `from`, `to`: optional ISO-8601 UTC timestamps. Defaults are `to = now` and
  `from = to - 24h`. `from < to` is required.
- `limit`: service overview `by_application` limit, default `50`, range `1..100`.

Invalid periods or limits return the standard `VALIDATION_ERROR` (422).

## Request capture

Every HTTP request except `/`, `/health`, `/ready`, `/docs`, `/redoc`, and
`/openapi.json` is recorded after the response in `api_request_logs` via a
separate async DB session. Requests authenticated with an API key store the
application id; admin/unauthenticated requests leave it null. Unhandled
exceptions are recorded as status `500` and re-raised. Capture failures are
logged and never fail the request.

## Metrics

Core metrics come from `api_request_logs` in the requested window:

- `requests`: log rows in window
- `server_errors`: status code `>= 500`
- `rate_limited`: status code `429`
- `error_rate`: `server_errors / requests` (`0` when no requests)
- `avg_latency_ms`: mean latency; `null` when no requests
- `p95_latency_ms`: 95th percentile latency (`percentile_cont(0.95)` on
  PostgreSQL with a portable fallback); `null` when no requests

`by_application` only includes applications with request logs in the window,
sorted by requests descending then application name, and capped by `limit`.
`by_application_total` is the distinct application count in the window.
Application slugs are derived from the application name (`alpha-app` for
`Alpha App`); missing applications fall back to the id for name and slug.

OCR and delivery details:

- `ocr_requests` / `failed_requests`: `ocr_requests` rows created in the window,
  and those with status `failed`.
- `jobs.queued` / `jobs.processing`: current all-time job backlog by status.
- `jobs.completed`: jobs with status `completed` and `finished_at` in window.
- `jobs.failed`: jobs with status `failed` or `dead` and `finished_at` in
  window (dead-lettered jobs are counted as failed).
- `webhooks.pending` / `failed` / `dead`: current all-time webhook delivery
  counts by status.
- `workers_online`: worker heartbeats seen in the last 60 seconds.

Application-scoped details join jobs and webhooks through
`job -> ocr_request.application_id`; `workers_online` remains service-wide.
Per-application rows also include window-scoped OCR counts and current
queued/processing job counts.

## Errors

- `UNAUTHORIZED` (401) without a valid admin session.
- `RESOURCE_NOT_FOUND` (404) when the application does not exist.
- `VALIDATION_ERROR` (422) for an invalid period, limit, or UUID.
