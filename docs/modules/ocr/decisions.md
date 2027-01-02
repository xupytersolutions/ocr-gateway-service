---
title: OCR module decisions
created: 2026-12-30
created_by: agent
updated: 2026-12-30
updated_by: agent
---

# OCR module — decisions

Evidence: `docs/benchmarks/ocr-benchmark-report.md`. Legacy
`ocr-service` is a functionality reference only; none of its
patterns, contracts, or code are carried over.

## D1. RapidOCR (PP-OCRv6 ONNX) is the first OCR provider

RapidOCR 3.10 ships PP-OCRv6 det/rec **small** ONNX models
(9.5 MB + 21 MB, plus a 572 KB orientation classifier). On CPU it
beat every alternative on the combined speed/accuracy/memory
frontier: invoice 1.65 s/sim 0.993, dense CJK page 8.3 s/sim 0.982,
peak RSS 536 MB bare / 757 MB across the extended internet set.
License and dependency footprint (onnxruntime + opencv) fit the
shared VPS; no PaddlePaddle, no torch, no poppler/tesseract
binaries.

Alternatives rejected: OnnxTR (2,669 MB peak, CJK failure, the
source of the prod memory incident), PP-OCRv6 via Paddle runtime
(same models, 15–20× slower on CPU), Tesseract (see D3).

## D2. Providers sit behind the KB factory/contract boundary

Per `conventions/provider-and-factories.md`: the OCR contract
(capabilities, `execute`, `health_check`) and canonical result
types live in the ocr module; adapters live under
`src/infrastructure/ocr/providers/<provider>/`; a config-driven
factory selects the active provider at startup (unknown keys fail
fast). RapidOCR is the first adapter; adding a provider later
(new adapter + config) must not touch pipeline/business code.
Tests run against a fake provider implementing the contract.

Provider selection (priority, per-KB provider boundary) is
server-side only and DB-configurable like the other gateways;
clients never name a provider. Failover on exception *and* on
quality (empty text / low avg word score) with attempts recorded
in metadata.

## D3. No Tesseract (or any fallback engine) in v1

RapidOCR ≥ Tesseract on every printed Latin/CJK case tested and
15–30× faster; Arabic is covered by rec-model swap (D5);
handwriting defeats both. Keeping the provider contract preserves
the option to add a fallback later without pipeline changes.

## D4. Table builder: PP-DocLayout regions + SLANet-plus structure

Rejected: legacy TATR. Its traced ONNX export loses half its
confidence (0.87 PyTorch → 0.29–0.59 ONNX depending on
preprocessing), dynamo export fails, the legacy export fixes
800×800 input, and prod never had the files mounted. Running TATR
in PyTorch would also import torch (~1 GB+) into the worker.

Finalized by spike XUP-165 (2026-12-30, see benchmark report
addendum):

1. **Region detection:** PP-DocLayoutV4 ONNX (official
   `PaddlePaddle/PP-DocLayoutV4_onnx`, 137 MB). Raw inference
   verified: `table` is the top detection at 0.99 confidence on
   both invoice and arXiv pages, ~1.0–1.4 s/page.
   Implementation must port the PaddleX postprocess (the raw
   PaddleDetection outputs are not plain DETR boxes). Interim
   fallback: ruling-line bbox (bordered) / word-cluster bbox.
2. **Structure:** RapidTable SLANet-plus ONNX (6.8 MB) on the
   crop, **structure-only** (`use_ocr=False`, 0.06–0.11 s).
   Perfect 4×4 grids on bordered, borderless, and degraded
   invoice crops. Complex span-heavy academic tables
   over-segment (arXiv Table 3: 184 cells) — accepted limit.
3. **Cell text:** assign *our* RapidOCR boxes — word-level primary
   (`return_word_box`), char-level (`return_single_char_box`)
   split for border-straddling words (failure measured:
   `25,000.0Rs` merged across the Rate/Amount border). Measured
   exact-match: clean invoice 9/16 word-level (failures are
   segmentation/boundary artifacts, row content complete),
   borderless 9/16, degraded 5/16 pre-deskew. Char-assisted
   assignment is the implementation requirement, plus deskew
   rung (D8) before the table stage on rotated pages.
4. **Fallback:** deterministic OpenCV ruling-line grouping —
   pixel-perfect grid in 0.01 s on clean bordered tables; needs
   deskew first on rotated scans. Cross-check/fallback only.

Spike gates verdict: table stage ≪10 s/page ✅; combined
RapidOCR+SLANet peak RSS 643 MB ✅; DocLayout session adds
~0.4 GB (budget monitored in implementation). Exact 16/16
cell strings not met — bounded by RapidOCR word segmentation,
not structure; accepted with char-split requirement above.

Implemented in XUP-179 (`infrastructure/ocr/tables/`, pure assignment in
`modules/ocr/tables.py`): DocLayout postprocess port passes
`im_shape` = the *resized* 800×800 shape (passing the original shape
double-scales boxes — probe-verified against the spike crop box);
containment dedup keeps the larger of nested table detections. Hybrid
assignment: word-level primary, char-level split only for
border-straddling words, nearest-cell fallback for centers in the dead
zone between structure boxes, same-line fragment merging via the
recognized line text (fixes `Am`/`ount`). Measured golden (warm):
invoice 14/16 exact, borderless 14/16, degraded 12/16; table stage
3–5 s/page; combined peak RSS 1.23 GB; no tables on the newspaper page.

## D5. Language routing swaps the rec model, not the engine

Detection stays PP-OCRv6-small. `language_hint` maps to a RapidOCR
`Rec` configuration (PP-OCRv5 per-language rec mobiles: arabic,
japan, korean, latin, cyrillic, devanagari, el, ta, te, th, eslav;
PP-OCRv6 tiers tiny/small/medium for multi-script). Arabic also
needs the `rapidocr[rtl]` extra (python-bidi). Rec models load
lazily per language and cache; memory per model ~10–20 MB.

## D6. VLMs are not in-process on this VPS

PaddleOCR-VL-0.9B (461 s/page, 5.5 GB) and Granite-Docling-258M
(43–643 s/page, 2.1–2.4 GB, empty-table failure) both violate the
2 GB budget and sync viability on CPU-only hardware. A future GPU
endpoint could be added as an async-only provider over HTTP
without pipeline changes (same contract, D2).

## D7. Page-level pipeline in a separate worker process

Ingest → probe → per-page route → preprocess → OCR → layout/tables
→ assemble, so failures/retries are per-page and results can be
partial. The API process never loads models; a worker
process/container owns ONNX sessions (email-gateway pattern).
Worker guardrails from the legacy incident: concurrency semaphore
(≤2), `MALLOC_ARENA_MAX=2`, ORT intra-op thread caps, periodic
worker recycling, compose memory limit, `/health` process-only
and `/ready` gated on worker heartbeat (KB health convention).

## D8. Quality-gated preprocessing retry ladder

Default: RapidOCR as-is (orientation classifier handles 180°
textlines). On low confidence only: deskew by detected-box angle →
CLAHE/grayscale → upscale small text → medium rec tier. Legacy
OpenCV profiles (`auto/clean/scan/mobile/fax/none`) map onto the
rungs; `none` disables. Handwriting/vertical-text results below
threshold are returned with `warnings`, not silently trusted.

## D9. PDF via PyMuPDF rasterization

Render pages at 200–300 dpi with PyMuPDF (no Poppler), respecting
per-key page/size limits. A native-text-layer fast path for
digital PDFs is a pipeline routing decision for the page router,
not a separate engine.

## XUP-205 auto language detection v1 (2026-12-31)

- `language_hint="auto"` enables doc-level rec-model selection; default remains
  `null` -> `ch` (backward-compatible). `language_detected` returns the resolved
  rec key.
- Pass 1 runs with default rec. If recognized text shows a dominant non-default
  script (Unicode ranges), rerun with the mapped rec model (cached engine).
- Zero/low-signal pass 1 (e.g. Arabic read by default rec) triggers bounded
  fallback probes over configured candidates; best readable result wins.
- No new model/dependency (heuristic + existing RapidOCR rec models). Follow-up:
  small script-ID ONNX for one-pass mixed-script robustness.

## XUP-194 response projections (2026-12-31)

- Added `response_format=full|text|markdown|lines` (POST, default `full`,
  backward-compatible) and `GET /api/v1/ocr/requests/{id}?format=...`.
- Projection is applied at read/response time over the stored canonical
  `result_json` (no re-OCR, no schema change). Webhook payloads remain `full`.
- `text` renders a layout-preserving monospace view from line bboxes (positioned
  columns/totals, page separators) for direct LLM consumption.
- `markdown` renders layout blocks as paragraphs (line breaks preserved) and
  tables as GFM.
- `lines` returns flat reading-order records with `page,index,text,confidence,bbox`.

## XUP-178 implementation notes (2026-12-31)

- **Queue reliability.** Claim stays `FOR UPDATE SKIP LOCKED`; the worker
  heartbeats the job lease every `JOB_HEARTBEAT_INTERVAL_SECONDS` (lease
  `JOB_LEASE_SECONDS`, default 300 s). Terminal transitions are fenced by
  `(job id, status=processing, lease_owner)` via `UPDATE ... RETURNING id`, so a
  reclaimed stale worker cannot overwrite the new owner's result or enqueue a
  second webhook. A reconciler loop resets `processing` jobs whose lease
  expired to `queued` (immediate re-run); retry backoff is full-jitter
  exponential (`JOB_RETRY_BASE_SECONDS`/`JOB_RETRY_CAP_SECONDS`).
- **Webhooks.** One terminal event per job (`ocr.request.completed` /
  `ocr.request.failed`), unique `(job_id, event_type)` and stable
  `evt_<request-id-hex>` event id. Envelope/headers/signature contract:
  `docs/modules/ocr/webhooks.md`. Delivery claims use their own lease;
  retryable statuses are network errors, 408/425/429/5xx; other 4xx (and 410)
  dead-letter immediately; exhaustion ends in `dead`. Signing uses a single
  shared `WEBHOOK_SIGNING_SECRET` (per-application secrets deferred until the
  admin UI manages them).
- **Idempotency.** `(application_id, idempotency_key)` stays the hard unique
  key; reusing a key with a different `content_hash` returns 409
  `IDEMPOTENCY_CONFLICT` instead of silently replaying. Without a key, identical
  `(application, content_hash, processing signature)` submissions collapse to
  the active request, and completed results are reused within
  `CONTENT_DEDUPE_TTL_HOURS` (default 24 h); failed requests are never reused.
- **Language routing.** Hints pass through one registry
  (`modules/ocr/languages.py`) accepting ISO codes and D5 names; unknown hints
  are a typed 400. Arabic installs the `rapidocr[rtl]` extra (python-bidi +
  khatt); the Arabic golden fixture (`arabic_newspaper.jpg`) yields >0 lines
  with Arabic characters via the PP-OCRv5 arabic rec swap.
- **Sync soft-timeout.** Unchanged contract: timeout with `webhook_url` returns
  the queued request with `data.async_converted=true`; without a webhook it
  returns 504 `OCR_TIMEOUT`. The job keeps running and delivers its webhook.
- **Remaining launch steps (ops, not code):** set a strong
  `WEBHOOK_SIGNING_SECRET` in the VPS `.env`, run `alembic upgrade head`
  (0002), deploy `compose.prod.yml` at `/opt/apps/shared/ocr-gateway-service`,
  run the memory soak against the full corpus (<2 GB worker RSS — the golden
  RSS gate already passes), then cut traffic and retire the legacy weekly
  restart cadence.
