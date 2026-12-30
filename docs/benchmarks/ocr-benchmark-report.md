# OCR Benchmark Report

Evidence base for the engine and table-builder decisions in
`docs/modules/ocr/decisions.md`. All runs on the Debian dev machine
(AMD Ryzen 5 5625U, 12 threads, 14 GiB RAM, **no NVIDIA GPU**) unless
noted; production target is the shared CPU-only VPS (11 GiB, many
co-tenants), so CPU time and peak RSS are first-class metrics.

- **Hard budget:** inference worker peak RSS < 2 GB.
- **Sync viability:** ~60 s soft timeout (legacy prod config).

## Corpus

Core (fixed across every engine):

| Input | Description |
|---|---|
| `invoice_table.png` (1600×1100) | Synthetic invoice, bordered 4×4 table, known ground truth |
| `demo_official.png` (1524×1368) | PaddleOCR official demo — dense Chinese newspaper page |
| `legacy_test.png` (200×50) | Legacy service smoke image ("Hello World") |

Extended (internet sources, Wikimedia Commons / arXiv):

| Input | Description |
|---|---|
| `receipt_photo_pl.jpg` | Polish supermarket receipt photo (dot-matrix print) |
| `receipt_photo_at.jpg` | Austrian receipt photo (German) |
| `arxiv_p1.png` | *Attention Is All You Need* p.1 rendered @200 dpi (PyMuPDF) |
| `invoice_degraded.jpg` | Invoice rotated 3°, blurred, contrast 0.55, JPEG q38 |
| `handwritten_letter.jpg` | 1951 cursive English letter (American Red Cross form) |
| `japanese_newspaper_1874.png` | Vertical traditional Japanese newspaper |
| `japanese_handwritten.jpg` | Vertical Japanese handwriting photo |
| `arabic_newspaper_1831.jpg` | Arabic/Ottoman newspaper page (low-res 300px source) |

## Core corpus results

Times are per page on CPU. Similarity = `difflib.SequenceMatcher`
ratio of whitespace-joined text vs ground truth (invoice) or the
PP-OCRv6 reference output (newspaper demo).

| Engine | Invoice | Newspaper demo | Tiny strip | Peak RSS |
|---|---|---|---|---|
| **RapidOCR 3.10 (PP-OCRv6 small, ONNX)** | **1.65 s**, sim 0.993 | **8.3 s**, sim 0.982, 143 lines | 1.4 s | **536 MB** |
| OnnxTR legacy (`fast_base`+`crnn_vgg16_bn`) | 1.9 s, sim 0.985 | 10.4 s, sim 0.015 (garbage) | 1.2 s | **2,669 MB** ❌ |
| PP-OCRv6 via Paddle runtime (mkldnn off*) | 34 s | 123 s | 1.6 s | not measured |
| PaddleOCR-VL 1.8-0.9B (paddlex pipeline) | 461 s | >20 min (killed) | — | 5.1–5.6 GB ❌ |
| Granite-Docling 258M (transformers, fp32) | 43 s | 643 s | 17 s | 2.1–2.4 GB ❌ |

\*Paddle CPU hits a PIR/oneDNN `NotImplementedError` unless mkldnn is
disabled (same workaround as legacy `app/main.py`), inflating its
times. Granite-Docling generation measured 5.8–7.8 tok/s with KV
cache on (2.0 tok/s with cache off — a footgun to avoid).

Qualitative notes:

- **RapidOCR:** invoice errors limited to adjacent-cell merges
  (`RateAmount`, `Rs 25,000.0Rs …`); newspaper CJK near-perfect,
  143/143 lines vs reference; multi-column pages interleave lines
  by y-coordinate (layout stage must fix reading order).
- **OnnxTR:** fast but memory grows per job in a fresh process
  (369 MB after model load → 848 MB → 1,456 MB → 2,669 MB across
  three sequential images); CJK newspaper output is nonsense;
  tables always empty (TATR models absent).
- **PaddleOCR-VL:** best document understanding observed — layout
  blocks with labels/bboxes, reading order, perfect HTML table on
  the invoice — but CPU-infeasible (see VL section).
- **Granite-Docling:** perfect body text and structure labels on
  the invoice, but the table block was emitted **empty**
  (`table_cells=[]`); CJK character accuracy visibly below PP-OCR;
  tiny strip image produced a repetition loop (×6). Apache-2.0.

## Extended set (RapidOCR default = PP-OCRv6 small)

Whole-process peak RSS across all eight documents: **757 MB**.

| Document | Time | Lines | Avg conf | Verdict |
|---|---|---|---|---|
| Polish receipt photo | 4.3 s | 43 | 0.97 | Excellent — amounts/dates exact |
| Austrian receipt photo | 3.4 s | 49 | 0.98 | Excellent |
| arXiv page @200 dpi | 7.1 s | 59 | 0.99 | Excellent; affiliation columns interleave |
| Degraded invoice | 2.2 s | 20 | 0.99 | Very robust to rotation/blur/contrast |
| Cursive handwriting | 3.7 s | 34 | 0.88 | Partial — printed parts perfect, cursive ~65% of words |
| Japanese newspaper (vertical) | 9.4 s | 127 | 0.72 | Garbled — vertical text defeats recognition |
| Japanese handwriting (vertical) | 1.5 s | 5 | 0.81 | Fragments only |
| Arabic newspaper (default model) | 3.3 s | **0** | — | Detection/recognition miss |

**Arabic rec-model swap (proven):** with
`Rec.lang_type=arabic`, PP-OCRv5 rec mobile ONNX, `rapidocr[rtl]`
installed: **20 lines** detected/recognized (scores 0.52–0.68 on
the 300px source). Detection stays PP-OCRv6; only `Rec` swaps.

## VLM feasibility (rejected for this service)

- PaddleOCR-VL-1.8-0.9B + PP-DocLayoutV4 via paddlex on CPU:
  invoice 461 s/page, dense page >20 min unfinished, 5.5 GB RSS.
  vLLM/SGLang backends require GPU (CPU unsupported upstream).
- Granite-Docling-258M: 43 s simple page / 643 s dense page,
  2.1–2.4 GB RSS — over budget, async-only at best, plus the empty
  table failure above.
- VLMs remain a possible future *async-only* provider behind an
  HTTP endpoint (GPU node), never in-process on this VPS.

## Table extraction experiments

### TATR (Microsoft Table Transformer) — rejected as-is

Exported `microsoft/table-transformer-detection` +
`...-structure-recognition` (note: legacy script's
`table-transformer-structure` id no longer exists upstream) to ONNX
and ran the legacy pipeline with RapidOCR word boxes:

| Variant | Detection confidence (invoice) | Result |
|---|---|---|
| Original PyTorch + HF processor | **0.865** | Correct box |
| ONNX traced export, HF squash-resize 800×800 | 0.59 | Box fires, top inset |
| ONNX traced export, legacy aspect-pad | 0.29 | Below 0.5 threshold → silently no table |
| ONNX dynamic H/W export | 0.38 | Still degraded (tracer bug) |
| Dynamo export | — | Fails (`torch.export` errors) |

Legacy export also fixes input at 800×800 (no dynamic H/W axes).
Net: TATR-via-ONNX loses ~half its confidence before preprocessing
mistakes; in the legacy prod deployment the model files were never
even mounted (`models/tatr/` empty), so tables never existed there.

### RapidTable SLANet-plus (chosen table builder)

`RapidTable` (RapidAI, same ecosystem as RapidOCR), SLANet-plus
ONNX (6.8 MB), structure-only mode (`use_ocr=False`) on the invoice
table crop: **0.11 s**, perfect 4×4 grid (16/16 cell boxes +
logic points). With RapidTable's internal line-level OCR fill, Rate
cells came back empty and amounts merged into Amount — the known
line-merge failure. Assigning **our RapidOCR word boxes** to SLANet
cells instead: 14/16 cells exact; remaining 2 lose an `Rs` prefix
because one RapidOCR word (`25,000.0Rs`) straddles the cell border.
Fix recorded for implementation: assign by **single-char boxes**
(`return_single_char_box=True`) or split border-straddling words by
character proportion.

Table *regions* on a full page still need detection: PP-DocLayout
family (official ONNX publishes exist, e.g.
`PaddlePaddle/PP-DocLayoutV4_onnx`) is the candidate; deterministic
OpenCV ruling-line grouping is the fallback for bordered tables.
Final selection is gated by the table-builder spike task.

## Production memory incident (context)

Legacy `ocr-service` on the VPS was found at **4.69 GiB idle**
(single uvicorn process, 28 days without restart; peak VmHWM
4.95 GiB — the reported "4.9 GB+"). Verified locally: cold import
~106 MB, ~363 MB after health-check-forced model load (`/health`
calls provider `health_check()` → `_get_model()`), ~1.25 GB
retained after two 1-page jobs, 2,669 MB peak across the core
corpus. Causes: health-check model loading, glibc/ORT arena
retention across 4 executor threads, no memory limits, no worker
recycling. Container restart reclaimed to 322 MB (warmed). The new
service must avoid all of these by design (see decisions).

## Artifacts

Raw outputs were generated during the benchmark session under
`~/paddle-bench/`, `~/granite-bench/`, `~/rapid-bench/` on the dev
machine (per-image txts/scores/boxes JSON, VLM markdown/JSON,
TATR exports and probe logs). Key numbers above are reproducible
from those artifacts; the gateway repo's test fixtures should
pin the invoice + newspaper cases as golden tests.

## Addendum: table-builder spike (XUP-165, 2026-12-30)

Samples: bordered invoice, borderless variant (same GT grid),
degraded invoice (3° rotation/blur), arXiv Table 3 (p9, 13 cols,
rowspans, booktabs rules). Method: known crop → SLANet-plus
structure-only → RapidOCR word/char assignment; ruling-line
geometry on bordered samples; PP-DocLayoutV4 ONNX raw inference
on full pages.

| Sample | SLANet grid | Structure time | Assignment (exact cells) |
|---|---|---|---|
| Invoice bordered | 4×4 perfect | 0.07–0.11 s | 9/16 word-level; char-split fixes Rate/Amount `Rs` merge |
| Invoice borderless | 4×4 perfect | 0.06 s | 9/16 (header↔row1 boundary spill) |
| Invoice degraded (rotated) | 4×4 perfect | 0.06 s | 5/16 pre-deskew; deskew rung required |
| arXiv Table 3 | 184 cells, 20×17 (over-segmented) | 0.20 s | Spans mishandled; values partly misplaced |

- Combined RapidOCR + SLANet process peak RSS: **643 MB**;
  DocLayout session alone ~485 MB cumulative in its own process.
- Ruling-line geometry: exact grid on clean bordered in 0.01 s;
  fails rotated/degraded without deskew (axis-aligned kernels).
  Line-unit assignment inherits the Rate/Amount merge (8/16).
- PP-DocLayoutV4 ONNX (137 MB, squash-800 preprocess per
  `inference.yml`): `table` class top-1 at 0.99 on invoice and
  arXiv pages, 1.0–1.4 s/page. Raw outputs are PaddleDetection
  format (`im_shape`/`scale_factor` inputs, 300-query tensors);
  box decoding requires the PaddleX postprocess port — tracked
  in XUP-167, not a model limitation.
- TATR re-confirmed rejected (see above): PyTorch 0.865 →
  ONNX squash 0.59 / aspect-pad 0.29 / dynamic 0.38; dynamo
  export fails.

**Finalized (decisions.md D4):** PP-DocLayoutV4 regions +
SLANet-plus structure-only + RapidOCR word/char assignment,
ruling-line fallback. Known limit: complex span-heavy academic
tables degrade gracefully (structure present, cells noisy).
