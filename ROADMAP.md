# Development roadmap

A day is one milestone. Mark it complete once its checks pass. Keep any unfinished work with the milestone so the next change can pick it up.

## Reporting and repairs

- [x] **Day 1 — Design the service.** Document [roles](docs/requirements.md), [workflows](docs/user-workflows.md), [architecture](docs/architecture.md), [data](docs/database-design.md) and [API](docs/api-design.md). Check the [wireframe](docs/wireframe.html) layout. Static checks covered 320–1280 px. Live browser testing remains open for Day 9.
- [x] **Day 2 — Start the Python backend.** Set up Django, Django REST Framework, PostgreSQL with PostGIS, environment settings, logging and error handling. Define the custom user before the first migration. Document [local setup](docs/local-setup.md). Check that the live health endpoint returns 200, then 503 during a database outage, then 200 after recovery.
- [x] **Day 3 — Store reports.** Added [models, constraints and indexes](docs/database-design.md). Verified a fresh migration, a Day 2 upgrade, ticket uniqueness, concurrent retries and foreign keys. Loading the [demo data](docs/local-setup.md#4-load-demo-data-optional) twice kept three tickets. A 50-metre search found the pothole and streetlight.
- [x] **Day 4 — Sign in and control access.** Added [email verification, browser sessions, logout, password reset, profile edits, staff invitations and rate limits](docs/api-design.md#accounts-and-reference-data). Tested all five roles, a second citizen, another department, ended assignments and concurrent code use. [Local mail](docs/local-setup.md#5-try-an-account) stays on the development machine. Native tokens remain separate and outside the browser API.
- [x] **Day 5 — File a report.** Added [submission and owner-only tracking](docs/api-design.md#submit-a-report) with a category, title, description, coordinates and up to three private photos. Tested invalid input, simultaneous retries, unique tickets, the first event, photo cleanup on failure and another citizen's access.
- [ ] **Day 6 — Find the location.** Add consent-based GPS, a movable Leaflet pin, manual entry, address lookup, ward matching and a clustered, filterable nearby map. Test denied permission, an unknown ward, provider failure and public redaction.
- [ ] **Day 7 — Route work.** Build the municipal queue, department rules, officer view and worker assignments. Filter overdue work and audit changes. Verify another department cannot read or reassign a ticket.
- [ ] **Day 8 — Track repairs.** Enforce transitions, evidence, rejection reasons, duplicate links, reopening, overdue reminders and feedback. Exercise the full timeline, two concurrent edits and attempts to skip a step.

## Citizen experience and analysis

- [ ] **Day 9 — Build the citizen website.** Connect the report, tracking, map, account, notification, help and privacy pages. Check keyboard navigation, phone layouts, English and Tamil.
- [ ] **Day 10 — Suggest a category.** Prepare licensed, labelled images and separate train, validation and test splits. Try a small PyTorch model. Record the dataset, model version, precision, recall, F1 and accuracy on held-out data when available. Test correction and the no-model path.
- [ ] **Day 11 — Flag possible duplicates and urgency.** Compare location, category, time, text and images. Explain priority suggestions and allow overrides. Check nearby unrelated reports, a genuine duplicate and a serious hazard with no votes.
- [ ] **Day 12 — Make the site installable.** Add a manifest, icons, service worker and offline drafts. Test reconnect, retry, logout and account switching. Record which Android and iOS features were verified on devices.
- [ ] **Day 13 — Notify and measure.** Add in-app updates, background email, overdue checks and ward and department reports. Test delivery retries, access scopes, resolution times and feedback totals against known fixtures. Add exports if time permits.

## Release

- [ ] **Day 14 — Test the complete service.** Run unit, API, database, browser, privacy, upload, offline, AI fallback and load tests. Fix regressions, check the query plan for nearby searches and rehearse backup restoration. Record results and remaining risks.
- [ ] **Day 15 — Prepare the demo release.** Add Docker and CI, deployment and rollback steps, demo fixtures, a walkthrough and a short demo recording. Check HTTPS, private storage, PostgreSQL, Redis and workers in an approved environment. Run smoke tests before publishing a release. Record any missing hosting access or pending deployment steps.

Use synthetic reports throughout development. Keep credentials, uploads, training data and model weights out of Git.
