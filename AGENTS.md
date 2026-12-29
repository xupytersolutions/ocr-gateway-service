# AGENTS.md

## Project

OCR Gateway Service (`prj_ocr-gateway-service-ctzgd1`, Linear `P-XUP-17`:
https://linear.app/xupyter/project/ocr-gateway-service-3fad33a2).
Provider-agnostic OCR gateway. Follow Xupyter KB conventions.

## Commands

- `make dev` - run locally
- `make check` - lint + format check + typecheck + tests (required before PR)
- `make build` - build package

## Rules

- Interact with the configured task management system and update task status/progress/links regularly; never work blindly without a tracked task.

- Use `uv` only (no pip/poetry). Use `make` targets, not raw commands.
- Keep files <= 250 lines, single purpose, layered flow (router -> service -> repository).
- No secrets in code; config via env (`.env.example`).
- Update docs when behavior changes.
