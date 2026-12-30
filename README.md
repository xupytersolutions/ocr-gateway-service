# OCR Gateway Service

Provider-agnostic OCR gateway for Xupyter applications: extract text, tables,
and layout from images and PDFs through OnnxTR/Tesseract providers, sync or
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
```

Set `DATABASE_URL` in `.env`. For the shared container network use the
`xupyter-db` host.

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

## Layout

- `src/app/api/` - router composition (`/api/v1` prefix)
- `src/app/core/` - central config/logging/errors/http client/endpoints
- `src/app/db/` - db engine/session
- `src/app/modules/` - feature modules (router/service/repository)
- `tests/` - unit/integration tests

## Docs

- Architecture: `docs/architecture.md`
- OCR module: `docs/modules/ocr/` (requirements, overview, decisions)
- Benchmarks: `docs/benchmarks/ocr-benchmark-report.md`

## Endpoints

- `GET /health` - liveness
- `GET /ready` - readiness (DB check; 503 on failure)
- `GET /api/v1/*` - business API (prefix via `API_PREFIX`)
