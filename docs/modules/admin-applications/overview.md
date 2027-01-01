---
title: Admin applications module overview
created: 2027-01-01
created_by: agent
updated: 2027-01-01
updated_by: agent
---

# Admin applications

Applications are tenant boundaries for OCR API keys and requests. Every OCR
request is owned by one application.

## Endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/v1/admin/applications` | List applications |
| POST | `/api/v1/admin/applications` | Create an application |
| PATCH | `/api/v1/admin/applications/{application_id}` | Rename or enable/disable an application |

All endpoints require an admin session; mutations and list requests currently
require the CSRF header as part of the admin API contract.

## List query contract

`GET /admin/applications` uses the shared pagination contract:

- `skip`, `limit`
- `page`, `size` (page mode computes skip)
- `search` (case-insensitive name match)
- `filter=is_active:true|false`
- `sort=created_at|name|is_active`; prefix `-` for descending

Default sort is `-created_at`; default page size is `DEFAULT_PAGE_SIZE` and the
maximum is `MAX_PAGE_SIZE`.

List responses include:

```json
{
  "data": [{ "id": "...", "name": "billing", "is_active": true }],
  "meta": {
    "total": 1,
    "skip": 0,
    "limit": 20,
    "requestId": "...",
    "correlationId": "..."
  }
}
```

## Errors

- `RESOURCE_NOT_FOUND` (404) when the application does not exist.
- `VALIDATION_ERROR` (422) for invalid names, filters, or pagination values.
- `CSRF_INVALID` (403) for missing/invalid CSRF tokens or untrusted origins.
