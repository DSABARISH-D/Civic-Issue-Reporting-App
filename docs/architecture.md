# How a report moves through the system

Use one Django project for the website and the REST API. Both call the same Python functions for creating a ticket, checking permissions and changing its status. A form submission and a mobile retry must follow the same rules.

```mermaid
flowchart TD
    Web["Responsive website and PWA"] --> Pages["Django views and templates"]
    Web --> API["Django REST Framework"]
    Pages --> Core["Python services and permissions"]
    API --> Core
    Core --> DB[("PostgreSQL and PostGIS")]
    Core --> Photos[("Private image storage")]
    Core --> Queue["Redis task queue"]
    Queue --> Worker["Celery worker"]
    Worker --> DB
    Worker --> Photos
    Worker --> Mail["Email delivery"]
    Worker --> Model["Optional model inference"]
```

## Where changes belong

| Django app | Responsibility |
| --- | --- |
| `accounts` | Custom user, staff roles, registration, login, profile and access checks |
| `departments` | Departments, ward boundaries, public landmarks and category routing rules |
| `issues` | Reports, photos, assignments, state changes, evidence, feedback and history |
| `audit` | Append-only records of sensitive changes |
| `notifications` | In-app delivery records, email retries and reminders |
| `analytics` | Read-only summaries scoped to the staff member's department or municipality |
| `ai_engine` | Optional category, similarity and priority suggestions with model versions |

Keep assignments and feedback with issues while they share the same transaction. Add separate modules only when they need independent behaviour. Define the custom user in the initial accounts migration. Add any circular user and department references in a later migration.

## One submission

1. On `/map/`, the browser requests GPS only on a user action. The resident can move the pin or type coordinates. Django serves Leaflet and a fictional street plan locally. Address lookup uses PostGIS. The page sends no requests to external tile or address providers. Coordinate entry works during a map or lookup outage.
2. The server checks the session, CSRF token, input and image limits. It derives the reporter from the session. It decodes and re-encodes images into private storage under generated keys.
3. In one database transaction, reserve the submission key, match the original point to a ward, create the issue and photo references, append the first history entry and record a pending notification. Use a database sequence for the ticket number. Clean up unused uploads on rollback or replay.
4. Return the receipt as soon as the transaction succeeds. Notification delivery and periodic retries are planned for Day 13. The original ticket stays visible.
5. Later changes lock the issue, check scope and version again, apply an allowed transition and append an event in the same transaction. The server decides which events are safe for the resident to read.

See the [schema](database-design.md) and [request examples](api-design.md).

## Routing and assignment

The Django staff page and API use the same [queue query](../issues/queue.py) to apply access rules before filtering and pagination. The page posts changes to the [staff API](api-design.md#staff-queue-and-routing). The [routing service](../issues/routing.py) reloads the acting account and locks the ticket before checking the submitted version. It checks the active department and worker again while assigning. A failed audit write rolls back the whole edit, including any replacement assignment.

## Citizen pages

The citizen views render navigation and private report data on the server. Small same-origin JavaScript forms call the existing REST API with the current CSRF token. Page queries and API queries both start from `Issue.objects.visible_to(user)`. The public map keeps its separate redacted query. English and Tamil labels live in the presentation layer, while stored status and category codes remain stable.

## Category suggestions

Before submitting, a resident can request a [local suggestion](api-design.md#suggest-a-category) using one validated photo. This separate request loads the optional CPU model on demand. The browser discards old suggestions when the image changes and keeps the category editable. Report creation never starts inference or waits for the model. A valid signed hint allows the server to record the suggestion and decision separately from the chosen category.

## What can fail

| Failure | Behaviour |
| --- | --- |
| Database unavailable | Readiness returns 503. Never show a successful receipt until the write commits. |
| Client loses the receipt | Retry with the same submission key and content. Reuse the committed ticket. |
| Ward unknown | Keep the point and let municipal staff route the report manually. |
| Image storage unavailable | Explain the upload failure and keep the draft. Let the user retry or explicitly remove optional photos. |
| Classifier missing or unsure | Show the category list. Keep the resident's choice. |
| Two staff members update one ticket | Reject the stale version and ask that editor to refresh the timeline. |

## Operating boundaries

Use development and production settings with secrets provided through the environment. Keep debug output off in production. Log request IDs, durations and error codes. Keep precise locations, email addresses, tokens and image content out of logs.

Serve approved public summaries separately from private issue records. Do not send private descriptions or user identifiers to map providers. Restrict photo access to authorised viewers and short-lived links. Cache the app shell only. Keep offline drafts separate per account and clear them on logout.
