---
title: Admin API keys module overview
created: 2027-01-01
created_by: agent
updated: 2027-01-01
updated_by: agent
---

# Admin API keys

API keys authenticate OCR data-plane requests with
`Authorization: Bearer ogk_...`. The plaintext key is returned only when it is
created or rotated; the database stores its prefix and SHA-256 hash.

## Endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/v1/admin/applications/{application_id}/keys` | List keys for an application |
| POST | `/api/v1/admin/applications/{application_id}/keys` | Create a key |
| PATCH | `/api/v1/admin/applications/{application_id}/keys/{key_id}` | Update name, limits, or active state |
| POST | `/api/v1/admin/applications/{application_id}/keys/{key_id}/rotate` | Revoke the old key and issue a new one |

Key fields include per-key `max_file_size_bytes`, `max_pages`,
`rate_limit_per_minute`, `usage_count`, `last_used_at`, and `revoked_at`.

## List query contract

The key list uses the shared pagination contract:

- `skip`, `limit`, `page`, `size`
- `search` matches key name and prefix
- `filter=is_active:true|false`
- `sort=created_at|name|last_used_at`; prefix `-` for descending

The response `meta` contains `total`, `skip`, `limit`, `requestId`, and
`correlationId`.

## One-time key response

Create and rotate responses include `data.key` with the plaintext key. Rotation
also returns `data.rotated_from_id`. The old key is immediately marked inactive
and revoked.

## Errors

- `RESOURCE_NOT_FOUND` (404) when the application or key does not exist.
- `VALIDATION_ERROR` (422) for invalid limits or pagination values.
- `RATE_LIMITED` (429) is raised by the data-plane key limiter, not admin CRUD.
- `CSRF_INVALID` (403) for invalid admin CSRF state.
