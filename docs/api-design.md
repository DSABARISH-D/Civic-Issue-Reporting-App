# REST API design

The base path is `/api/v1/`. The health check, account routes and department list work now. Report submission, tracking, categories and optional services are planned. Use JSON unless a request includes photos.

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

## Submit a report (planned)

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

The browser and PWA use a Django session cookie. Start with `GET auth/csrf/`, keep the cookie and send the returned `csrfToken` in the `X-CSRFToken` header on every write, including registration and login. Fetch another token after login because Django rotates it. A future native client will use separate credentials. These routes neither issue nor accept bearer tokens.

Send the following paths relative to `/api/v1/`. All writes use JSON. Unknown fields are rejected on account forms. Verification and reset codes belong only in the request body. Keep them out of URLs.

| Method | Path | Use |
| --- | --- | --- |
| GET | `auth/csrf/` | Public. Returns a CSRF token and sets a cookie. |
| POST | `auth/register/` | Public. Send `email`. Returns 202 for new and existing addresses. Only a new address receives a citizen signup code. |
| POST | `auth/verify-email/` | Public. Send `token` and a new `password`. Optional fields are `first_name`, `last_name` and `language` (`en` or `ta`). Returns 201. Sign in separately. |
| POST | `auth/login/` | Public. Send `email` and `password`. Returns 200 with the profile and a session cookie. Invalid credentials return 403. |
| POST | `auth/logout/` | End the current session. Returns 204. |
| POST | `auth/password-reset/` | Public. Send `email`. Returns 202 even for unknown, disabled or demo accounts. Only active accounts with a password receive a code. |
| POST | `auth/password-reset/confirm/` | Public. Send `token` and the new `password`. Returns 204 and invalidates existing sessions. |
| GET, PATCH | `profile/` | Read your profile or edit your own `first_name`, `last_name` and `language`. Returns 200. |
| POST | `staff/` | Super admin only. Send `email`, `role` and, for an officer or worker, `department_id`. Returns 202. |
| GET | `departments/` | Municipal and super admins see active departments. Officers and workers see only their own active department. Citizens cannot use this route. |

Signup and invitation codes expire after one hour. The server signs the address, role and department. The account is created only when the recipient verifies the code and sets a password. One email can create one account. Password reset codes expire after 30 minutes and stop working after a password change or login. Invalid, expired and reused codes return 400.

Staff invitations require both the super admin role and Django superuser access. Allowed roles are `municipal_admin`, `officer` and `worker`. Municipal administrators have no department. The server checks the sender's authority and the department's active state again at verification. Both steps leave an audit entry.

### Request limits

Each route counts requests in its own ten-minute window. PostgreSQL shares the counters across processes. HTTP 429 includes a `Retry-After` header in seconds.

| Operation | Per IP | Per normalised email |
| --- | ---: | ---: |
| Registration, password reset request or staff invitation | 10 | 3 |
| Sign-in | 20 | 5 |
| Email verification or reset confirmation | 10 | — |
| Profile update | 30 | — |

### Report access

Use `Issue.objects.visible_to(request.user)` before looking up private reports. A citizen gets their own reports. A municipal administrator gets the whole queue. An officer gets reports routed to their active department. A worker gets current assignments in that department. A super admin has no automatic access to reports. Public summaries will need a separate redacted response, even for a report marked public.

The planned `GET categories/` route will return public category codes and translated labels.

## Reports and tracking (planned)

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
