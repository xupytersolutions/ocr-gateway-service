---
title: OCR module overview
created: 2026-12-30
created_by: agent
updated: 2026-12-31
updated_by: agent
---

# OCR module — overview

Provider-agnostic OCR for internal consumers: one stable API,
engines hidden server-side, sync for interactive use and async
(queue + webhook) for large documents. Business logic stops at
structured text out — no classification or entity extraction
(that belongs to consuming applications / the AI gateway).

## Pipeline (per page)

```
Submit ─► Ingest & validate ─► Page probe/route ─► Preprocess ladder
       ─► OCR provider (factory) ─► Layout grouping ─► Tables ─► Assemble
```

- **Ingest:** base64 / URL (SSRF-guarded) / multipart; magic-byte
  format detection; per-application size/page limits; PDF pages
  rasterized with PyMuPDF (FR-13). Bytes go to temp storage keyed
  by request id, never into Postgres (FR-14).
- **Page probe/route:** page image + optional native-text check
  decide the path (direct OCR vs preprocessed vs escalated model).
- **Preprocess ladder (D8):** raw first; escalate only on low
  confidence (deskew → CLAHE → upscale → medium rec tier).
- **OCR:** factory-selected provider adapter (D2). RapidOCR v1:
  PP-OCRv6-small det/cls/rec ONNX, `return_word_box` on,
  `return_single_char_box` inside table regions. Language hint
  swaps the rec model (D5); det/cls stay constant.
- **Layout:** word boxes grouped into blocks with column-aware
  reading order (XY-cut) — fixes the y-sort interleaving observed
  on multi-column pages.
- **Tables (D4):** layout regions → SLANet-plus structure →
  word/char assignment → ruling-line fallback. Table blocks
  replace their constituent word blocks in `layout[]` and carry a
  `table_ref`, mirroring the legacy result shape's semantics.
- **Assemble:** canonical result (`text`, `pages[]`, `layout[]`,
  `tables[]`, `language_detected`, `warnings`) + metadata
  (provider/model versions, per-stage timings, attempts).

## Execution model

- **Sync:** bounded wait on an inline job; soft-timeout +
  webhook converts to async (FR-04).
- **Async:** Postgres job row claimed with
  `FOR UPDATE SKIP LOCKED` + lease/heartbeat by the worker;
  retries with jittered backoff; webhook deliveries tracked in
  their own table (HMAC-SHA256, timestamp tolerance, dead state),
  plus a reconciler sweep for stuck jobs. Terminal transitions are
  lease-fenced, so a reclaimed job never commits twice. Submission
  dedupe is the unique idempotency key (409 on key/content mismatch)
  plus content-hash collapse for identical active/recent requests.
  Outbound event envelope, headers and signature verification:
  [`webhooks.md`](./webhooks.md).
- **Processes:** API container (auth, validation, admin) and
  worker container/process (all model loading) — see D7
  guardrails. `/health` is process-only; `/ready` checks DB +
  worker heartbeat/model-warm state.

## Known limits (by design, surfaced honestly)

- Cursive handwriting: partial recognition (~65% of words);
  returned with low-confidence `warnings` for consumer review.
- Vertical (traditional Japanese) text: recognition unreliable
  with horizontal-line models; same warning treatment.
- Exotic scripts without a PP rec model: typed
  `PROVIDER_UNAVAILABLE`-class error, never fabricated text.
