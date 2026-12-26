# REST API design

The base path is `/api/v1/`. The health check, accounts, departments, categories, reports, map queries, staff queue and repair workflow work now. Use JSON unless a request includes photos.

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

Sign in as a citizen, fetch a fresh [CSRF token](#accounts-and-reference-data) and select a category from `GET /api/v1/categories/`. Send `POST /api/v1/issues/` with an `Idempotency-Key` header containing a new UUID for this draft. Save that UUID until you have the receipt.

```json
{
  "title": "Pothole near the bus stand",
  "description": "The left lane has a deep pothole beside the entrance.",
  "category": "road_damage",
  "latitude": 11.5052,
  "longitude": 77.2383,
  "address": "Bus stand entrance, Demo Central"
}
```

Send a category slug, title (1–120 characters), description (1–2000 characters), latitude (−90 to 90) and longitude (−180 to 180). Coordinates must be finite. A landmark in `address` (up to 500 characters) and non-negative `accuracy_m` are optional. Manual coordinates work without GPS.

For photos, use `multipart/form-data` with the same fields and one `images` part per file. Send up to three still JPEG, PNG or WebP images, each at most 5 MiB and 16 megapixels. The total request limit is 16 MiB. The server checks the actual format, applies the orientation and stores private JPEG copies without the original metadata or filenames.

A new receipt returns 201 and a `Location` header pointing to the detail URL. Retrying the same draft returns 200 with the original receipt, even if the status has since changed. Use the same key, text, coordinates and photo bytes in the same order. Changing the content under that key returns 409. Another citizen can independently report the same problem.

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

The server takes the reporter from the session and rejects client-supplied ward, status, priority, assignment and visibility fields. The first submission matches the point to a ward. The owner's detail response includes the ward name in `ward` or `null` if there is no single match. A retry keeps the original match. Display the text as plain text. A failed photo upload leaves no ticket. Retry the whole draft after storage recovers.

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

Use `Issue.objects.visible_to(request.user)` before looking up private reports. A citizen gets their own reports. A municipal administrator gets the whole queue. An officer gets reports routed to their active department. A worker gets current assignments in that department. A super admin has no automatic access to reports. The public map uses a separate grouped response.

`GET categories/` is public. Each entry has a `slug`, `name_en` and `name_ta`. Send the slug as the report's `category`.

## Locations and nearby reports

These routes work without a login. Both POSTs require the CSRF cookie and header. Send addresses and precise coordinates in the JSON body. Queries use the local landmark directory and ward boundaries. They never search descriptions or addresses from reports.

| Request | Result |
| --- | --- |
| `POST locations/search/` with `{"address":"Station Road"}` | Up to six matches by landmark name or address, ignoring case. Send 2–120 characters. Each result has `name`, `address`, `latitude` and `longitude`. No match returns an empty list. |
| `POST locations/lookup/` with `{"latitude":11.5052,"longitude":77.2383}` | Returns `ward` and the nearest `landmark` and `address` within 200 m. Missing values are `null`. A shared boundary needs municipal review. |
| `GET issues/nearby/?latitude=11.506&longitude=77.238&radius_m=500` | Groups of approved public reports. Filter by `category` slug and `status` code. Radius is 1–5000 metres and defaults to 2000. |

Round the search centre to the nearest 0.002 degrees before putting it in a URL. The server uses the same grid for published positions and measures the radius to those positions. A smaller radius cannot reveal a more precise report location. Pagination uses `page` and `page_size` (default 20, maximum 100). The top-level `count` counts groups. Each group counts reports at one approximate point with the same category and status.

```json
{"latitude":11.506,"longitude":77.238,"category":"road_damage","status":"submitted","count":2}
```

Public results omit ticket numbers, identifiers, free text, contacts, photos and precise pins. Invalid input returns 400. If lookup returns 503, allow manual coordinates and submit without a suggested address.

## Reports and tracking

`{id}` is the issue UUID in the receipt. These personal routes require a citizen session. Another citizen gets 404 for a private ticket, history or photo, even if the ticket has a public summary. Missing sessions and staff accounts get 403. Staff use the separate queue below.

| Method | Path | Use |
| --- | --- | --- |
| POST | `issues/` | Submit a report |
| GET | `issues/mine/` | Own reports, optionally filtered by exact `ticket_number` |
| GET | `issues/{id}/` | Current details and the list of private image paths |
| GET | `issues/{id}/history/` | Events in version order with public notes |
| GET | `issues/{id}/images/{position}/` | Read a photo by its position, starting at 1. Each request checks ownership. |

Category, report and history lists use `count`, `next`, `previous` and `results`. Pass `page` and `page_size` to select a page. The default size is 20 and the maximum is 100. Personal reports appear newest first.

## Citizen website and updates

The responsive website uses the same session, CSRF checks and API services described above. These server-rendered pages remain useful before JavaScript loads, while JavaScript handles account writes, report submission, repair decisions and update read state.

| Page | Purpose |
| --- | --- |
| `/` | Public introduction and a signed-in resident's three most recently updated reports |
| `/account/` | Sign in, local registration and recovery requests, profile names, preferred English or Tamil language, and sign out |
| `/report/` | Private report form with manual coordinates, a map picker and an editable review step |
| `/reports/` and `/reports/{id}/` | Private report list, details, photos, repair evidence, timeline, confirmation, reopening and feedback |
| `/notifications/` | Private in-app status updates and read controls |
| `/map/` | Public, approximate synthetic report groups. In the form, the same-origin picker sends the selected pin to its parent in memory. The precise coordinates and address stay out of the URL. |
| `/help/` and `/privacy/` | Emergency boundary, reporting help and plain-language data handling |

`GET notifications/?unread=true` returns at most 100 in-app updates for the signed-in resident's own reports, newest first. Omit the filter to include read updates. Each item includes its ID, ticket number, issue ID, status, public note, event time and read time. `POST notifications/{id}/read/` records the first read time. Repeating the call preserves that time. Another user's update returns 404. Delivery jobs remain for Day 13.

### Planned report routes

| Method | Path | Use |
| --- | --- | --- |
| PATCH | `issues/{id}/` | Reporter corrects a submitted title, description, category or location |
| POST | `issues/{id}/vote/` | Register one vote per citizen on an approved public issue |

## Staff queue and routing

The [queue page](local-setup.md#8-try-the-staff-queue) and these routes share the same access rules. Municipal administrators can see all reports, officers see their active department and workers see only current assignments. An unrelated ticket or photo returns 404. Citizens, super admins and visitors get 403 on the staff API.

- `GET issues/` returns a paginated queue. Combine `department` and `ward` codes, `category` slug, `status`, `priority`, exact `ticket_number`, `overdue` and `unassigned`. Use `department=unrouted` to find tickets without a department or `unassigned=true` for tickets without a current worker. Both boolean filters accept `true` and `false`.
- `GET queue/{id}/` includes the description, coordinates, photo links, `history`, `resolved_at` and eligible workers for the current action. `assigned_to` is the worker UUID or `null`. `GET queue/{id}/images/{position}/` checks access again before serving the JPEG.
- Overdue means the ticket is open and its deadline has passed. The queue puts these tickets first, then sorts by priority, nearest deadline and oldest submission. Tickets without deadlines stay out of `overdue=true`.

Administrators see a `suggested_department_id` when the ward is known and the category has an active default team. They can choose a different team. Missing rules, unknown wards and inactive teams give no suggestion. An administrator must explicitly save the route.

Send the CSRF cookie and header with each POST. Include the last seen `version` in the JSON body. Success returns `id`, `status` and the new `version`. On 409 reload the ticket and review the current state before retrying. Routing, verification, reassignment and priority notes can contain up to 500 characters and stay out of the citizen timeline.

| Method | Path | Additional fields |
| --- | --- | --- |
| POST | `issues/{id}/status/` | Administrator starts review of a submitted report with `"status":"under_review"`. |
| POST | `issues/{id}/route/` | Administrator selects an active `department_id` before assignment. Optional `reason` and ISO 8601 `due_at`. Omit the date to preserve it or send `null` to clear it. Times without an offset use Asia/Kolkata. Routing preserves the status. |
| POST | `issues/{id}/verify/` | Administrator or receiving officer verifies a routed report under review. Optional `note`. |
| POST | `issues/{id}/assign/` | Administrator or receiving officer sends the current `department_id` and an active `worker_id` from that team for a verified report. Only administrators can replace the worker on an assigned or in-progress job. A replacement requires a `reason` and preserves the status. |
| POST | `issues/{id}/priority/` | Administrator changes an open ticket's `priority` with a required `reason`. |

## Repairs and feedback

Every POST below requires the current `version` and a [CSRF token](#accounts-and-reference-data). A stale version or a skipped [step](user-workflows.md#ticket-lifecycle) returns 409. The assigned worker, an officer in the ticket's department or a municipal administrator can start and resolve an assigned repair. The department, worker and assignment must still be active.

| Request | When and how to use it |
| --- | --- |
| `POST issues/{id}/status/` | During review, an administrator can send `"status":"rejected"` and a required `reason` for the reporter. |
| `POST issues/{id}/duplicate/` | During review, an administrator sends the UUID of another open report in `original_id` and an internal `reason`. Self-links, chains and cycles are refused. |
| `POST issues/{id}/status/` | Start an assigned job with `"status":"in_progress"`. |
| `POST issues/{id}/resolve/` | For work in progress, send multipart fields `version`, `repair_note` (1–2000 characters) and 1–3 `images` parts. Use the [report photo limits](#submit-a-report). |
| `GET issues/{id}/evidence/{evidence_id}/` | Follow a link in a resolved history event to read a private JPEG. Each request checks the reporter or current staff access and the ticket that owns the photo. |
| `POST issues/{id}/status/` | The reporter confirms a resolved repair with `"status":"closed"`. Administrator closure requires `ALLOW_ADMIN_CLOSURE` (off by default) and a reason. |
| `POST issues/{id}/reopen/` | The reporter or administrator sends a `reason` to return a resolved or closed ticket to review. A new assignment is required after verification. |
| `POST issues/{id}/feedback/` | After closure, the reporter can give one integer `rating` from 1 to 5 per ticket and an optional `comment` of up to 1000 characters. |

Reasons can contain up to 500 characters. The reporter sees rejection, closure and reopening reasons and repair notes in `public_note`. A resolved event includes its own `evidence` links even after reopening. The personal detail response includes `resolved_at` (cleared on reopening), `feedback` and, for duplicates, `original_status`. A duplicate reveals only the original's current status. Its reporter cannot use the link to access the original ticket or photos.

For example, if the reporter sees a resolved ticket at version 7, send `{"version":7,"status":"closed"}` to `status/`. If the response has version 8, send `{"version":8,"rating":4,"comment":"The crossing is clear."}` to `feedback/`. Reopening preserves any existing rating.

Run [the local reminder command](local-setup.md#8-try-the-staff-queue) to flag overdue tickets. The staff queue returns `reminded: true` for a recipient while that deadline is overdue. Reminders leave the ticket version and resident history unchanged.

## Suggest a category

A signed-in resident can send `POST /api/v1/ai/classify/` with the session CSRF header and one multipart field named `photo`. Use the same JPEG, PNG or WebP limits as a report (5 MiB and 16 megapixels). The server validates and re-encodes the image before local inference. This endpoint keeps no photo, ticket or analysis row. It allows 30 requests per client address in ten minutes.

On success, HTTP 200 includes `suggestion` with a category slug in `category`, a score in `confidence` and a `model_version`. The separate `category_hint` is an opaque signed value. The server returns `{"suggestion": null}` when the model is disabled, unavailable, below the 0.80 cutoff or suggests an unlisted category. A failed request also leaves the full category list available.

When the resident uses or corrects the suggestion, the form can include `category_hint` with the [report](#submit-a-report). The required `category` is always the resident's final choice. The hint is valid for one hour, for that account and the same first photo. A changed photo, expired signature or different account causes the server to ignore the hint. The hint does not affect retries, priority or routing. See the [model limits](category-model.md).

## Planned services and reports

| Method | Path | Use |
| --- | --- | --- |
| POST | `ai/duplicates/` | Implemented: staff-only candidate matches within their access scope, with score, band and reasons. Body: `issue_id`, optional `limit` (1–20). Suggestions only; staff still link duplicates manually. |
| POST | `ai/urgency/` | Implemented: staff-only urgency suggestion within their access scope. Body: `issue_id`. Returns a 0–100 score, `suggested_priority`, plain-language `reasons`, per-factor points and the inputs used (category risk, votes, age, overdue, linked duplicates). A serious hazard scores high even with no votes. Suggestion only: it never changes priority; an administrator decides through `issues/{id}/priority/`, and the audit log records `priority_suggestion_accepted` or `priority_suggestion_overridden` with the suggested and chosen values. |
| GET | `analytics/summary/` | Implemented: scoped ward/department/category/status/priority counts, overdue, resolution-time and feedback totals. Administrators see all reports; officers only their own department (403 for any other). Filters: `department` (code or `unrouted`), `ward` (code or `unknown`), `date_from`, `date_to` (inclusive, at most 366 days). See [analytics](analytics.md). |
| GET | `analytics/export.csv` | Implemented: the same scoped summary as a CSV download, aggregate rows only, formula-safe text cells. Same filters and permissions as the summary. |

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
