# Database design

PostgreSQL stores the ticket and its history. PostGIS stores the original point and ward boundaries. Private object storage holds image bytes. The [first migration](../accounts/migrations/0001_initial.py) creates the custom user with a UUID, unique lower-case email, role and language. The department link and the other models are planned for Day 3.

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

Use a sequence for the numeric part of the ticket and the local creation year for its prefix. Allow gaps. A reopened issue clears its current resolution time and closes its open assignment. Earlier resolutions remain in history.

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
| AuditLog | Optional actor and issue, action, target ID, reason, request ID and time. Append only. Use a system actor for scheduled actions. |

## Constraints worth testing

- Enforce uniqueness on `(reported_by, submission_key)` and `(issue, version)` for history. Concurrent submissions with the same key must return a single receipt.
- Use a partial unique constraint on assignment issue ID where the end time is null. End the previous assignment and create its replacement in one transaction.
- Index reporter and creation time for the citizen list, department and status for the work queue, and due time for open work. Use GiST indexes on issue points and ward boundaries.
- Lock the source and target in a stable order before marking a duplicate. Link only to a non-duplicate open report. Never expose the other reporter's private record.
- Preserve actor references when disabling a user. Use synthetic records until retention and deletion policies are agreed.
