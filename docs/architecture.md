# Architecture

OCR Gateway Service (`prj_ocr-gateway-service-ctzgd1`, Linear
`P-XUP-17`): provider-agnostic OCR (text, layout, tables) over
HTTP, sync or async with webhooks, for Xupyter-internal consumers.
Polyrepo FastAPI service on the KB stack; legacy `ocr-service` is
a functionality reference only.

## System context

- **Consumers:** internal applications with an application API key.
- **Admin:** cookie session + CSRF (bootstrap-first-admin),
  applications/keys/config/providers/requests — same pattern as
  the ai/email/storage gateways, designed for the unified
  Platform Admin console.
- **Data:** PostgreSQL (fresh schema, JSONB payloads), temp file
  storage (never document bytes in the DB), async job + webhook
  tables claimed by the worker.
- **Processes:** API (no models) + worker (all ONNX inference),
  per `docs/modules/ocr/decisions.md` D7.

## Modules

- Platform foundation (XUP-177/XUP-191): `admins`/`admin_sessions`,
  `applications`/`api_keys`, `config`, `ocr_requests`/`jobs`/
  `webhook_deliveries`, `worker_heartbeats` (Alembic
  `0001_initial_platform`). Admin cookie+CSRF auth, Bearer-key data
  auth with per-key rate limiting and SSRF-guarded URL ingest;
  API/worker split with heartbeat-gated `/ready`. Admin applications,
  keys, and config use the shared `{data, meta}` envelope and
  `skip/limit/page/size/search/filter/sort` pagination contract;
  integration tests and CI run against Postgres.
- [Admin auth](modules/admin-auth/overview.md),
  [applications](modules/admin-applications/overview.md),
  [API keys](modules/admin-keys/overview.md),
  [runtime config](modules/admin-config/overview.md),
  [overview analytics](modules/admin-overview/overview.md), and
  [OCR requests](modules/ocr-requests/overview.md) document the HTTP
  modules and their stable response/error contracts.
- Sync OCR core (XUP-180): provider contract/factory in
  `modules/ocr/`, RapidOCR + fake adapters in
  `infrastructure/ocr/providers/`, PyMuPDF ingest, probe-triggered
  preprocessing ladder (deskew → bilateral+CLAHE grayscale →
  upscale; best attempt by avg score), column-aware layout.
  API enqueues job + temp file and (sync) polls the worker
  result; the worker owns all model loading.
- [ocr](modules/ocr/overview.md) — requirements,
  [decisions](modules/ocr/decisions.md) (RapidOCR-first provider
  factory, table builder, rejected alternatives),
  [benchmark report](benchmarks/ocr-benchmark-report.md)
  (all engine/table experiments, <2 GB budget evidence).

## Principles

- KB conventions govern structure: router → service → repository,
  providers behind factory contracts in
  `src/infrastructure/ocr/providers/`, `{data, meta}` envelope with
  `requestId`/`correlationId`, central exception/error handling,
  shared pagination, and `/health` + `/ready`.
- Budgets are architectural constraints, not tuning: worker peak
  RSS < 2 GB, sync p95 < 2 s for single-page images.
