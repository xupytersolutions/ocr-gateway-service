# OCR webhook contract

Outbound webhooks for async OCR requests (FR-03). The worker signs every
delivery with the shared `WEBHOOK_SIGNING_SECRET`; consumers verify the raw
request body before trusting it.

## Event envelope

The POST body is JSON:

```json
{
  "id": "evt_<request-id-hex>",
  "event": "ocr.request.completed",
  "created_at": "2026-12-31T06:40:00+00:00",
  "data": {
    "id": "<request-uuid>",
    "status": "completed",
    "mode": "async",
    "application_id": "...",
    "idempotency_key": null,
    "filename": "invoice.png",
    "error": null,
    "result": { "...canonical OcrResult..." }
  }
}
```

Events:

- `ocr.request.completed` — `data.result` holds the canonical OCR result.
- `ocr.request.failed` — `data.error` holds `{code, message, status_code}`.

`id` is stable for the lifetime of a request, so retries of the same event
carry the same event id. Deduplicate on it.

## Headers

| Header | Value |
|---|---|
| `Content-Type` | `application/json` |
| `User-Agent` | `ocr-gateway-service` |
| `X-Webhook-Event-Id` | Stable event id (`evt_...`) |
| `X-Webhook-Delivery` | Delivery attempt-row UUID (changes per event only) |
| `X-Webhook-Event` | Event type |
| `X-Webhook-Timestamp` | Unix seconds when the attempt was signed |
| `X-Webhook-Signature` | `v1=<hex HMAC-SHA256>` |

## Signature

The signature covers `timestamp + "." + raw_body` (the exact bytes received,
not a re-serialized JSON object):

```
signed_payload = f"{X-Webhook-Timestamp}.".encode() + raw_body
expected = "v1=" + hmac_sha256(WEBHOOK_SIGNING_SECRET, signed_payload).hexdigest()
```

Verify with constant-time comparison and reject timestamps outside
`WEBHOOK_TIMESTAMP_TOLERANCE_SECONDS` (default 300 s).

Python example:

```python
import hashlib, hmac, time

def verify(secret: str, headers, body: bytes) -> bool:
    ts = headers["x-webhook-timestamp"]
    if abs(int(time.time()) - int(ts)) > 300:
        return False
    expected = "v1=" + hmac.new(
        secret.encode(), f"{ts}.".encode() + body, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, headers["x-webhook-signature"])
```

## Retries, backoff, dead-letter

- Deliveries are claimed with `FOR UPDATE SKIP LOCKED` and a lease
  (`WEBHOOK_LEASE_SECONDS`, default 120 s); an expired lease is reclaimed.
- Retryable failures: connection/timeout errors, HTTP 408/425/429 and 5xx.
- Non-retryable 4xx (and HTTP 410) move the delivery straight to `dead`.
- Retryable failures use full-jitter exponential backoff
  (`WEBHOOK_RETRY_BASE_SECONDS` 5 s, cap `WEBHOOK_RETRY_CAP_SECONDS` 3600 s)
  up to `WEBHOOK_MAX_ATTEMPTS` (default 5), then the delivery is `dead`.
- Delivery state (`pending` / `processing` / `delivered` / `dead`) and
  attempts are tracked in `webhook_deliveries`; the unique
  `(job_id, event_type)` constraint guarantees one terminal event per job.

## URL policy

Webhook URLs are validated at submission (http/https syntax) and again before
each delivery (SSRF guard: no localhost/private/link-local targets unless
`URL_ALLOW_HTTP=true` for plain HTTP). A URL blocked at delivery time dead-letters
the event without an HTTP call.
