---
title: OCR module requirements
created: 2026-12-30
created_by: agent
updated: 2026-12-31
updated_by: agent
---

# OCR module requirements

Functional parity with legacy `ocr-service` behavior, reimplemented
on KB conventions (see `decisions.md`). Benchmark gates come from
`docs/benchmarks/ocr-benchmark-report.md`.

> **Implementation status (2026-12-31):** FR-01/02/06–11/13/14/16 shipped in
> XUP-177/180/179; FR-03/04/05/12 shipped in XUP-178 (queue leases/reclaim,
> HMAC webhooks with retries/dead-letter, idempotency + content-hash dedupe,
> language routing incl. Arabic). FR-15 admin request history/stats and the
> VPS cutover/soak remain launch follow-ups. Webhook contract:
> [`webhooks.md`](./webhooks.md).

## Functional requirements

| ID | Requirement | Priority |
|---|---|---|
| FR-01 | Submit a document (PDF/image) via base64, URL, or multipart upload; formats PDF/PNG/JPEG/BMP/TIFF; per-application size/page limits (DB-configurable) | P0 |
| FR-02 | Synchronous processing returning text, per-page results, layout blocks, tables, detected language, warnings, and processing metadata (provider, model, timings, attempts) | P0 |
| FR-02a | Response projections (no re-OCR): `response_format=full|text|markdown|lines` (POST, default `full`) and `GET ?format=` project the stored canonical result; `text` is layout-preserving (bbox-positioned) for direct LLM use, `markdown` renders GFM tables, `lines` returns flat line records with bbox | P1 |
| FR-03 | Asynchronous processing: queued job, status polling by request id, HMAC-signed webhook delivery with independent retries and dead-letter state | P0 |
| FR-04 | Sync soft-timeout with `webhook_url` auto-converts to async; without webhook it hard-fails with a typed timeout error | P1 |
| FR-05 | Idempotent submission: DB-unique `(application_id, idempotency_key)` plus content-hash dedupe; duplicate webhook/job delivery never double-processes | P0 |
| FR-06 | Provider-agnostic processing behind the factory contract (D2); RapidOCR first adapter (D1); server-side priority + circuit breaker per provider; quality-based fallback recorded in metadata | P0 |
| FR-07 | Word- and char-level boxes from the provider (`return_word_box`, `return_single_char_box` in table regions) preserved into layout blocks | P0 |
| FR-08 | Table extraction per D4 (regions → SLANet-plus structure → word/char cell assignment → ruling-line fallback), spike-gated | P0 |
| FR-09 | Reading-order/layout assembly (column-aware grouping) so multi-column pages do not interleave | P1 |
| FR-10 | Page-level pipeline with per-page retry/checkpointing and partial results | P1 |
| FR-11 | Quality-gated preprocessing ladder (D8): deskew, CLAHE, upscale, medium-model escalation; per-request profile including `none` | P1 |
| FR-12 | Language routing via rec-model swap (D5): arabic, japan, korean, latin, cyrillic, devanagari, el, ta, te, th, eslav, ch/en multi; `language_hint=auto` selects script via Unicode heuristic + bounded zero-text fallback probes and returns resolved `language_detected` (doc-level, v1) | P1 |
| FR-13 | PDF ingestion by PyMuPDF rasterization @200–300 dpi with page/size guards | P0 |
| FR-14 | Temp document storage outside the DB, deleted after processing + TTL sweep; bytes never stored in Postgres | P0 |
| FR-15 | Admin: cookie session + CSRF (bootstrap-first-admin), applications, hashed API keys (shown once, per-key limits/revoke/rotate/usage), runtime config, provider toggle/priority/circuit state, request history + stats | P0 |
| FR-16 | URL document fetching with SSRF guards (scheme/host allowlist policy, private-IP block, streaming size cap, timeout) | P0 |

## Non-functional requirements

| ID | Requirement | Gate |
|---|---|---|
| NFR-01 | Worker peak RSS (inference path) under load | **< 2 GB** (benchmark: RapidOCR bare 536 MB; extended set 757 MB) |
| NFR-02 | Sync latency, single-page image, CPU | P95 < 2 s target (invoice-class measured 1.65 s) |
| NFR-03 | No model loading in the API process; `/health` process-only, `/ready` via worker heartbeat | legacy incident regression-proof |
| NFR-04 | Every request traceable by request id; `X-Request-Id`/`X-Correlation-Id` end-to-end (KB api-contracts) | — |
| NFR-05 | Golden-corpus regression tests pinned from the benchmark inputs (invoice fixture incl. table-cell expectations per FR-08 gates above) | CI |
| NFR-06 | Handwriting / vertical-text low confidence surfaces as `warnings`, never silent garbage | avg word score threshold |

## Acceptance highlights

- Invoice fixture: RapidOCR sim ≥ 0.99 vs ground truth; table
  ≥14/16 cells exact with char-assisted assignment (borderless ≥12/16),
  table stage <10 s/page warm, no tables on non-table pages (FR-08,
  XUP-179 acceptance; 16/16 bounded by RapidOCR recognition, see D4).
- Newspaper demo: ≥143 lines, sim ≥0.98 vs PP-OCRv6 reference.
- Arabic sample at adequate resolution: >0 lines via arabic rec.
- Worker RSS stays < 2 GB across the core corpus run sequentially.
