# REST API design

The base path is `/api/v1/`. Only the health check is implemented so far. The remaining routes describe the planned API. Use JSON unless a request includes photos. The browser and PWA use Django sessions with CSRF protection for writes, including login. A future native client can use separate tokens. The planned public routes cover service health, registration, sign-in, account recovery and approved public data.

## Check readiness

`GET /api/v1/health/` runs a PostGIS query without a login. A working database returns HTTP 200 and `{"status":"ok"}`. An unavailable database or missing extension returns HTTP 503 with this body.

```json
{
  "code": "not_ready",
  "message": "Service temporarily unavailable.",
  "fields": {}
}
```

Both responses disable caching and include an `X-Request-ID` header. The server keeps database credentials, version strings and exception details out of the response.

## Submit a report

Send `POST /api/v1/issues/` with an `Idempotency-Key` header containing a new UUID for this draft. The same resident reuses the key on retries. A second request with the same key and content returns the original receipt. Changing the content under an existing key returns 409.

```json
{
  "title": "Pothole near the bus stand",
  "description": "The left lane has a deep pothole beside the entrance.",
  "category": "road_damage",
  "latitude": 11.5052,
  "longitude": 77.2383,
  "address": "Bus stand entrance, Sathyamangalam"
}
```

Use `multipart/form-data` with the same fields and one `images` part per photo for uploads. The address and photos are optional. Validate the [field lengths](database-design.md) and [upload limits](requirements.md) on the server. Latitude must be between −90 and 90, longitude between −180 and 180. Reject non-finite values. Ignore GPS availability when the user entered a valid point manually.

A new receipt returns 201 and a `Location` header pointing to the detail URL. A successful replay returns 200.

```json
{
  "id": "e6a78417-3425-40fb-8c72-29ca387363e6",
  "ticket_number": "CIV-2026-000002",
  "status": "submitted",
  "priority": "medium",
  "version": 1,
  "created_at": "2026-12-12T05:30:00Z"
}
```

The server sets the reporter, status, priority and assignment. Reject attempts to set those fields in a public form. A title containing markup must display as plain text.

## Accounts and reference data

All routes below are relative to the base path. Require a signed-in user unless the route is public.

| Method | Path | Use |
| --- | --- | --- |
| GET | `health/` | Public readiness, 200 when the PostGIS query succeeds and 503 otherwise. Omit configuration and exception details. |
| POST | `auth/register/` | Public citizen registration |
| POST | `auth/verify-email/` | Confirm a one-time email token |
| POST | `auth/login/` | Start a browser session |
| POST | `auth/logout/` | End the current session |
| POST | `auth/password-reset/` | Request a reset with the same response for unknown addresses |
| POST | `auth/password-reset/confirm/` | Consume the reset token and set a new password |
| GET, PATCH | `profile/` | Read or update own name and language |
| GET | `categories/` | Public list of active codes and translated labels |
| GET | `departments/` | List departments available to the staff member |

## Reports and tracking

`{id}` is an issue UUID. Apply the [role and ownership checks](requirements.md) before exposing an object. Return 404 for tickets outside the caller's scope. Use 403 for a forbidden action on a visible ticket.

| Method | Path | Use |
| --- | --- | --- |
| POST | `issues/` | Submit a report |
| GET | `issues/` | Staff queue filtered by department, ward, category, status, priority or overdue flag |
| GET | `issues/mine/` | Own reports, optionally filtered by exact ticket number |
| GET | `issues/nearby/` | Public summaries by latitude, longitude and radius in metres. Return approximate locations only. |
| GET | `issues/{id}/` | Private details for reporter or authorised staff |
| PATCH | `issues/{id}/` | Reporter corrects a submitted title, description, category or location |
| GET | `issues/{id}/history/` | Chronological events visible to this user |
| POST | `issues/{id}/vote/` | Register one vote per citizen on an approved public issue |
| POST | `issues/{id}/feedback/` | Owner rates a closed repair from 1 to 5 and may include a comment |

List responses use `count`, `next`, `previous` and `results`. Default to 20 items, capped at 100. Order tickets by newest creation time and ID, history by increasing version.

## Changes to a ticket

Each change below includes the last seen `version`. Recheck it in the write transaction. Return 409 on stale data or an invalid [transition](user-workflows.md). Return the updated status and version on success. Keep a reason with decisions that affect a resident.

| Method | Path | Additional fields |
| --- | --- | --- |
| POST | `issues/{id}/status/` | `status` for starting review, starting work, closing or rejecting. Rejection requires `reason`. |
| POST | `issues/{id}/route/` | `department_id` chosen by a municipal administrator |
| POST | `issues/{id}/verify/` | Optional review note |
| POST | `issues/{id}/assign/` | `department_id` and `worker_id`. Reassignment also requires a reason. |
| POST | `issues/{id}/priority/` | `priority` and `reason` |
| POST | `issues/{id}/duplicate/` | `original_id` and `reason` |
| POST | `issues/{id}/resolve/` | Multipart repair note and at least one evidence photo |
| POST | `issues/{id}/reopen/` | `reason` from the reporter or administrator |

## Optional services and reports

| Method | Path | Use |
| --- | --- | --- |
| POST | `ai/classify/` | Suggest a category from a validated photo. Allow a manual choice. |
| POST | `ai/duplicates/` | Return candidate matches for staff review within their access scope |
| GET | `notifications/` | List the signed-in user's notifications |
| GET | `analytics/summary/` | Scoped counts, repair times and ratings for administrators and officers |
| GET | `reports/export/` | Optional export with the same filters and permissions as the summary |

## Errors

Return 400 for invalid fields, 413 for oversized uploads, 415 for unsupported media and 429 for request limits. Include a stable code for translation, a short message and field errors where relevant. Never include stack traces.

```json
{
  "code": "invalid_report",
  "message": "Check the location.",
  "fields": {
    "latitude": ["Enter a value between -90 and 90."]
  }
}
```
