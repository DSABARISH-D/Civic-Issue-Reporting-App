# Database design

PostgreSQL stores each ticket and its history. PostGIS stores the original point and ward boundaries. The [photo service](../issues/photos.py) stores re-encoded photos privately and keeps generated keys, checksums, byte counts and display order in the database. The [first migration](../accounts/migrations/0001_initial.py) creates the custom user with a UUID, unique lower-case email, role and language. The [next migration](../accounts/migrations/0002_user_department.py) links staff to departments.

## Routing and repair

```mermaid
erDiagram
    DEPARTMENT |o--o{ USER : employs
    DEPARTMENT |o--o{ CATEGORY : handles
    USER ||--o{ ISSUE : reports
    CATEGORY ||--o{ ISSUE : describes
    WARD |o--o{ ISSUE : contains
    DEPARTMENT |o--o{ ISSUE : receives
    ISSUE ||--o{ ISSUE_IMAGE : includes
    ISSUE ||--o{ ASSIGNMENT : tracks
    DEPARTMENT ||--o{ ASSIGNMENT : accepts
    USER ||--o{ ASSIGNMENT : performs
    ISSUE ||--|{ STATUS_HISTORY : records
    STATUS_HISTORY ||--o{ RESOLUTION_EVIDENCE : documents
```

A department can receive a report before a worker has been chosen. The current department lives on the issue. The current worker comes from the one open assignment. Expose that worker as `assigned_to` in staff responses. This avoids storing a second copy that can go stale.

| Model | Important fields and rules |
| --- | --- |
| User | UUID, unique normalised email, password hash, role, optional department, language, active flag. Require a department for officers and workers. |
| Department | UUID, unique code, display name, active flag. Retire a department without erasing past assignments. |
| Category | Unique slug, English and Tamil labels, optional default department. Staff can override the suggested route. |
| Ward | Unique code, name and multipolygon in SRID 4326. An unmatched point stays unassigned for review. |
| Landmark | Unique name, address and geographic point in SRID 4326. Only public reference places belong here. |
| IssueImage | Issue, private object key, content type, byte count, checksum and display order. Unique order per issue. |
| Assignment | Issue, department, worker, assigned by, start time and nullable end time. Restrict workers to the selected department. |
| StatusHistory | Issue, version, previous and new status, actor, public note and timestamp. The first entry has no previous status. Keep internal notes separate. |
| ResolutionEvidence | Resolution event, worker, repair note, private image key and upload time. Keep evidence tied to that attempt when work reopens. |

## Issue

| Field | Type and rule |
| --- | --- |
| `id`, `ticket_number` | UUID primary key and unique human reference such as `CIV-2026-000001` |
| `reported_by`, `category` | Required references to User and Category |
| `title`, `description` | Trimmed text, 1–120 and 1–2000 characters |
| `location` | Required geographic point, SRID 4326. Convert API longitude to X and latitude to Y. |
| `address`, `accuracy_m` | Optional landmark or approximate address and optional non-negative GPS accuracy in metres |
| `ward`, `department` | Nullable references until the location and route are confirmed |
| `priority`, `status` | Constrained codes from [requirements](requirements.md) and [workflows](user-workflows.md) |
| `duplicate_of` | Nullable reference to the canonical issue. Require it only for a duplicate. Disallow self-links and cycles. |
| `is_public` | False by default. Only a separately approved, redacted summary may be published. |
| `submission_key`, `request_hash` | UUID from the submitting client and a digest of normalised content including image checksums |
| `version` | Positive integer starting at 1. Increment on every change to the ticket. |
| `created_at`, `updated_at`, `due_at`, `resolved_at` | Timezone-aware timestamps stored in UTC. Deadline and resolution can be empty. Display local times in Asia/Kolkata. |

PostgreSQL generates the ticket number using the year in Asia/Kolkata and [one sequence](../issues/migrations/0001_ticket_numbers.py). The sequence continues across years, permits gaps and expands beyond six digits. A ticket number grants no access. When a repair reopens, the workflow must clear its current resolution time and end its open assignment. Earlier resolutions stay in history.

## Conversation and follow-up

```mermaid
erDiagram
    ISSUE ||--o{ COMMENT : has
    USER ||--o{ COMMENT : writes
    ISSUE ||--o{ ISSUE_VOTE : receives
    USER ||--o{ ISSUE_VOTE : casts
    ISSUE ||--o| FEEDBACK : receives
    USER ||--o{ FEEDBACK : gives
    ISSUE ||--o{ AI_ANALYSIS : informs
    STATUS_HISTORY ||--o{ NOTIFICATION : triggers
    USER ||--o{ NOTIFICATION : receives
    ISSUE ||--o{ OVERDUE_REMINDER : needs
    USER ||--o{ OVERDUE_REMINDER : receives
    USER |o--o{ AUDIT_LOG : acts
    ISSUE |o--o{ AUDIT_LOG : concerns
```

| Model | Important fields and rules |
| --- | --- |
| Comment | Issue, author, text, visibility and timestamp. Staff-only comments stay off the citizen timeline. |
| IssueVote | Issue, citizen and time. One vote per citizen per approved public issue. |
| Feedback | Unique issue, reporter, rating from 1 to 5, optional comment and time. Only after closure. |
| AIAnalysis | Issue, task, model version, suggestion, optional confidence, review decision and time. Never replace the reporter's input. |
| Notification | Event, recipient, channel, delivery state, read time and attempts. Unique per event, recipient and channel. |
| OverdueReminder | Issue, recipient, deadline and creation time. One reminder per issue, recipient and deadline. Only the current overdue deadline appears in the queue. |
| AuditLog | Optional actor and issue, action, target ID, reason, request ID and time. Append only. Use a system actor for scheduled actions. |

## Database rules and application checks

- Each reporter can use a submission key once. The [submission service](../issues/submission.py) hashes the normalised fields and original file checksums in upload order. A matching retry returns the same receipt. A changed draft with the same key returns 409. The history table allows one row per issue and version.
- Only one assignment per issue can have an empty end time. At assignment time a trigger checks that the worker is active and belongs to the active department handling the issue. End the previous assignment and create its replacement in one transaction.
- [Staff changes](../issues/routing.py) lock the actor and the scoped ticket, check its version and commit the update and audit entries together. A route and a deadline change share a request ID. Assignment audit entries point to the assignment row. Each status change adds a public history event and one pending in-app notification. Internal changes also increment the ticket version, so public history versions can have gaps.
- A duplicate can link only to an open original. The [repair workflow](../issues/repairs.py) locks both tickets in UUID order. A trigger rejects chains and cycles. Existing links survive closure of the original.
- A repair saves the resolution event, evidence, timestamp, audit record and pending in-app update together. The event identifies who submitted the evidence. Each photo records the assigned worker. Failed writes remove the newly stored files. Closing or reopening ends the assignment.
- [Database triggers](../issues/migrations/0004_check_issue_records.py) check that a vote comes from an active citizen on a public issue, feedback comes from the reporter after closure, and evidence belongs to a resolution event. The API must still check who is making each request.
- GiST indexes cover issue points, landmarks and ward boundaries. [Ward matching](../issues/locations.py) uses `ST_Covers`. Only a single matching ward is stored. Unmatched points and overlaps need review.
- The [private distance query](../issues/models.py) uses PostGIS geography distances in metres. The [public search](../issues/locations.py) first limits approved candidates to the radius plus 200 m. This covers the maximum displacement from snapping to a 0.002° grid. The final radius check, grouping and ordering use the grid points. Separate indexes support the reporter list, department queue and open deadlines.
- PostgreSQL rejects updates and deletes on audit entries. Foreign keys protect past actors and assignments. Disable retired accounts to retain that history.
- The [account limits](../accounts/limits.py) table stores a keyed hash for each route and IP or email, a count and an expiry. Updates lock the counter row. The next limited request removes expired counters. Signup codes are signed, and reset codes depend on the current password hash. Neither code is stored in this table.
- The first ticket, photo references, initial history event and pending in-app notification commit together. Failed writes trigger cleanup of uploaded files. See the [local reporting checks](local-setup.md#6-file-and-track-a-report).
- A valid [category hint](api-design.md#suggest-a-category) on a new report adds one `AIAnalysis` in that transaction. It records the suggested slug, model version, score and whether the reporter chose that category. A replay returns the first receipt without adding another decision. The hint itself stays out of the database.
