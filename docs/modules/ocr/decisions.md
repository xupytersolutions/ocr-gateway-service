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

Chosen direction (to be finalized by spike task):

1. **Region detection:** PP-DocLayout ONNX (official ONNX publish
   exists; V4 line) finds table regions on the page.
2. **Structure:** RapidTable SLANet-plus ONNX (6.8 MB) on the crop,
   **structure-only** (`use_ocr=False` measured 0.11 s, perfect
   4×4 on the invoice fixture).
3. **Cell text:** assign *our* RapidOCR word boxes (enable
   `return_word_box`, and `return_single_char_box` inside table
   regions to split border-straddling words — measured failure:
   `25,000.0Rs` merged across the Rate/Amount border) to cells by
   overlap/center containment.
4. **Fallback:** deterministic OpenCV ruling-line grouping for
   bordered tables when structure confidence is low.

Spike gates: invoice 16/16 cells, one borderless-table sample,
table stage < 10 s/page, worker peak RSS < 2 GB.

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
