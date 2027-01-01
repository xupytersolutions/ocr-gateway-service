---
title: Admin runtime config module overview
created: 2027-01-01
created_by: agent
updated: 2027-01-01
updated_by: agent
---

# Admin runtime config

Runtime configuration stores operator-editable JSON values in the `config`
table. Deployment configuration still comes from environment variables; this
module is for runtime-tunable settings exposed to the admin console.

## Endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/v1/admin/config` | List runtime config entries |
| PUT | `/api/v1/admin/config/{key}` | Create or replace a config entry |

Both endpoints require an admin session and CSRF protection.

## List query contract

The list endpoint uses the shared pagination contract:

- `skip`, `limit`, `page`, `size`
- `search` matches key and description
- `sort=key|updated_at`; prefix `-` for descending

Each item contains `key`, JSON `value`, optional `description`, and
`updated_at`.

## Upsert

`PUT /admin/config/{key}` accepts:

```json
{ "value": { "provider_priority": ["rapidocr"] }, "description": "..." }
```

The response is the stored entry in the standard `{data, meta}` envelope.

## Errors

- `VALIDATION_ERROR` (422) for an invalid JSON body or filter.
- `CSRF_INVALID` (403) for invalid admin CSRF state.
