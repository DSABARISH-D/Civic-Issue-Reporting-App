# What the service needs to do

People often know the nearest landmark but have no street number. After reporting a problem, they need to know who has it and whether a repair actually happened. A municipal team needs one queue for each department, a way to combine reports of the same fault and a record of who changed the ticket.

The first version serves one simulated municipality in English and Tamil. The example departments and limits below are starting values for the demo. A municipality would need to approve routing, service times, retention and publication rules before real use.

## Roles and boundaries

| Role | May read | May change |
| --- | --- | --- |
| Citizen | Own reports and history, plus approved public summaries | Submit, correct a submitted report, support a public issue, confirm a fix, reopen and rate own repairs |
| Municipal administrator | All reports in the municipality and department performance | Review, reject, link duplicates, set priority, route, assign, reassign and oversee closure |
| Department officer | Reports routed to their department and its totals | Verify a routed report, assign a worker in the department and update repairs |
| Field worker | Current assignments and the details needed for the repair | Start work and submit evidence for assigned tickets |
| Super admin | Account, department, permission and audit settings | Provision staff, manage roles and configure routing and closure rules |

A public visitor sees approved summaries only. A super admin needs a separate operational grant to handle reports. Apply the same checks to lists, detail pages, photos, exports and API actions. A ticket number is a lookup key. Knowing it grants no access.

## First working version

1. **Account.** Verify the citizen's email. Provide login, logout, password reset, profile and language settings. Public registration always creates a citizen.
2. **Report.** Collect a title, description, category and point on a map. Accept a landmark and up to three optional photos. Allow a manual pin or coordinates when GPS is denied. Show a preview and let the citizen edit it. Show an emergency notice before submission.
3. **Receipt.** Issue one unique ticket and a dated first event. A retry of the same submission returns that receipt. A different resident's report gets its own record even if it describes the same pothole.
4. **Triage.** Show unassigned reports in the municipal queue. Let administrators route work and record a reason for rejecting a report, changing priority or linking a duplicate. Officers can verify reports already routed to their team.
5. **Repair.** Give a worker the location, description and assignment. Require a repair note and after photo to resolve. Show the resident a timeline, available before and after photos, and ways to confirm or dispute the result. Keep prior attempts after reopening.
6. **Follow-up.** Send in-app and email updates for status changes. Flag overdue work against configured deadlines. Let the resident rate the final repair once. Show aggregate workload and time to resolution by ward, category and department.

[See the allowed steps and alternative paths](user-workflows.md).

## Starting categories

| Department suggestion | Categories |
| --- | --- |
| Roads | Road damage, traffic issues |
| Sanitation | Garbage collection, pollution |
| Water supply | Water leakage |
| Electrical | Streetlight failure, electrical hazards |
| Drainage | Drainage problems, sewage problems |
| Parks | Fallen trees |
| Municipal review | Public property damage, other civic issues |

Routing suggestions are editable. If a rule is missing or the ward cannot be identified, keep the report in municipal review.

## Priority

| Level | Example | What staff do |
| --- | --- | --- |
| Critical | Exposed live wire | Flag for immediate human attention |
| High | Water leaking across a busy road | Place near the top of the repair queue |
| Medium | Pothole on a side road | Use the normal queue |
| Low | Faded paint on a public bench | Group with routine maintenance |

New tickets start at medium unless flagged for urgent review. Staff can raise or lower a priority with a recorded reason. Low vote counts must never downgrade a hazard. The service does not dispatch emergency help.

## Quality checks

| Concern | Acceptance check |
| --- | --- |
| Privacy | A second citizen cannot get the first citizen's report or images, even with its ID. Public results omit names, contacts, free text, exact pins and original photos. |
| Access | Reject role changes through profile edits. Restrict staff by role, department and current assignment on each request. Record sensitive changes without copying report text into logs. |
| Images | Accept decodable JPEG, PNG or WebP up to 5 MiB each and 16 megapixels. Re-encode without metadata. Reject invalid content before publishing a ticket. |
| Accessibility | Complete the form at 320 px wide, by keyboard and without GPS. Use visible labels, focus indicators, text status and field-level errors in both languages. |
| Reliability | Retrying a slow request creates one ticket. Two competing updates cannot both succeed with the same version. A queue, map or model outage must leave manual reporting usable. |
| Performance | Demo target for 10,000 sample tickets and 20 concurrent users is a 95th percentile below 500 ms for a 20-item list, excluding network latency. Measure and report the environment before claiming it. |
| Operations | Use HTTPS, secure cookies, CSRF checks, request limits and private media in production. Restore a test backup before release. |

## Later additions

Offline drafts, a public map and notifications extend the core flow. Optional image classification suggests a category the resident can change. Similarity search suggests a match an administrator can confirm. Explain how each priority suggestion was made. Never auto-merge, reject or close a complaint based on a prediction.

A native app, multiple cities, live government integrations and public photo sharing are outside the first demo. Public photos would require review and removal of identifying details, including faces and number plates.
