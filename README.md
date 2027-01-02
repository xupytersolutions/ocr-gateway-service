# OCR Gateway Service

Provider-agnostic OCR gateway for Xupyter applications: extract text, tables,
and layout from images and PDFs through RapidOCR/OpenCV providers, sync or
async with webhook delivery. Independent rebuild on the Xupyter FastAPI
stack; legacy `ocr-service` is a functionality reference only.

## Project

- Project ID: `prj_ocr-gateway-service-ctzgd1`
- Linear project: `P-XUP-17` (OCR Gateway Service)
- Repo: https://github.com/xupytersolutions/ocr-gateway-service

## Where things live

| Key | Where |
| --- | --- |
| tracking | https://linear.app/xupyter/project/ocr-gateway-service-3fad33a2 |
| chat | unknown |
| knowledge | https://github.com/xupytersolutions/xupyter-knowledge-base |
| environment | unknown |

## Stack

- Python 3.12, FastAPI, Pydantic v2
- PostgreSQL + SQLAlchemy 2 async + asyncpg, Alembic migrations
- RapidOCR (PP-OCRv6 ONNX) provider adapters via factory, OpenCV preprocessing ladder, SLANet-plus table builder
- uv package manager, Makefile tasks, Ruff, Pyright strict, pytest

## Setup

```sh
cp .env.example .env
uv sync --all-groups
./scripts/setup-hooks.sh

Installs pre-commit and configures repo `.githooks/` (`pre-commit`, `commit-msg`, `post-checkout`, `post-merge`, `prepare-commit-msg`).
```

Set `DATABASE_URL` and a long random `WEBHOOK_SIGNING_SECRET` in `.env`
(both required). For the shared container network use the `xupyter-db` host.

Integration tests are Postgres-first. They use `TEST_DATABASE_URL` and default
to `postgresql+asyncpg://zaid@/ocr_gateway_test?host=/var/run/postgresql`;
create the local database with `createdb ocr_gateway_test` or point
`TEST_DATABASE_URL` at a disposable test database. The test schema is dropped,
created, and truncated by the test fixtures.

## Tasks

```sh
make dev
make check
make build
```

## Run (Docker)

```sh
docker compose up --build
```

Uses env-driven port (`PORT`, default 8012) and joins the external
`platform` network.

Table extraction (XUP-179, worker only): PP-DocLayoutV4 regions +
SLANet-plus structure + RapidOCR word/char assignment, ruling-line and
word-cluster fallbacks. Mount the DocLayout ONNX under `./models`
(`DOC_LAYOUT_HOST_DIR`, default `./models`) and set
`DOCLAYOUT_MODEL_PATH=/models/PP-DocLayoutV4_onnx/inference.onnx`; without
it, bordered tables fall back to ruling lines. Results carry `tables[]`
(id, page, bbox, rows, cells with spans/confidence, source) and layout
blocks of type `table` with `table_ref`; `metadata.timings_ms.tables_ms`
reports the table stage.

## Layout

- `src/app/api/` - router composition (`/api/v1` prefix)
- `src/app/core/` - central config/logging/errors/http client/endpoints
- `src/app/db/` - db engine/session
- `src/app/modules/` - feature modules (router/service/repository)
- `tests/` - unit/integration tests
- `api-collection/` - Bruno collection (admin auth/apps/keys/config, OCR data API, health)

## Async jobs and webhooks

Jobs are claimed with `FOR UPDATE SKIP LOCKED`, lease-heartbeated by the
worker, reclaimed by a reconciler after lease expiry, and retried with
jittered backoff. Terminal job state enqueues one HMAC-SHA256-signed webhook
event (`ocr.request.completed` / `ocr.request.failed`) with stable event id,
independent retries and a dead-letter state. Submission dedupe is the unique
idempotency key (409 on key/content mismatch) plus content-hash collapse for
identical active/recent requests. Language hints swap the rec model
(`ar`/`zh`/`ja`/`ko`/`ru`/`hi`/`el`/`ta`/`te`/`th`/...). See
[`docs/modules/ocr/webhooks.md`](docs/modules/ocr/webhooks.md) for headers,
signature verification and retry semantics.

## Docs

- Architecture: `docs/architecture.md`
- Admin modules: [`admin-auth`](docs/modules/admin-auth/overview.md),
  [`admin-applications`](docs/modules/admin-applications/overview.md),
  [`admin-keys`](docs/modules/admin-keys/overview.md),
  [`admin-config`](docs/modules/admin-config/overview.md)
- Data API: [`ocr-requests`](docs/modules/ocr-requests/overview.md)
- OCR engine module: `docs/modules/ocr/` (requirements, overview, decisions, webhooks)
- Benchmarks: `docs/benchmarks/ocr-benchmark-report.md`

## Endpoints

- `GET /` - service metadata
- `GET /health` - liveness (process-only, no DB/model load)
- `GET /ready` - readiness (DB + fresh worker heartbeat; 503 on failure)
- `POST /api/v1/admin/auth/bootstrap` / `login` / `logout`, `GET /api/v1/admin/auth/me` - admin cookie session + CSRF; CSRF token is in `data.csrfToken`
- `/api/v1/admin/applications`, `/api/v1/admin/applications/{id}/keys`, `/api/v1/admin/config` - admin CRUD (CSRF required); list endpoints support `skip/limit/page/size/search/filter/sort` and return `meta.total/skip/limit`
- `POST /api/v1/ocr/requests` (base64/URL) and `POST /api/v1/ocr/requests/upload` (multipart), `GET /api/v1/ocr/requests/{id}` - data API (Bearer API key); sync mode waits for the worker (timeout converts to async with `webhook_url`, else typed `OCR_TIMEOUT`), async queues a job; idempotent via `(application_id, idempotency_key)` plus content-hash dedupe; replay state is in `data.idempotent`, `data.deduped_by`, and `data.async_converted`; `language_hint` selects the rec model

All business success responses use `{data, meta}` with `meta.requestId` and
`meta.correlationId`; errors use `{data: {errors}, status, meta}`.

Run migrations with `make db-migrate`; run the worker with `make worker`
(separate process, `MALLOC_ARENA_MAX`/ORT thread caps, 2GB compose limit).
