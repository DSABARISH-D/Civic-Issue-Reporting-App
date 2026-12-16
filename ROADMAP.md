# Development roadmap

A day is one milestone. Mark it complete once its checks pass. Keep any unfinished work with the milestone so the next change can pick it up.

## Reporting and repairs

- [x] **Day 1 — Design the service.** Document [roles](docs/requirements.md), [workflows](docs/user-workflows.md), [architecture](docs/architecture.md), [data](docs/database-design.md) and [API](docs/api-design.md). Checked the [wireframe](docs/wireframe.html) in Chromium at 320, 390 and 1280 px during Day 6. Editing, duplicate submission, tracking and reset passed.
- [x] **Day 2 — Start the Python backend.** Set up Django, Django REST Framework, PostgreSQL with PostGIS, environment settings, logging and error handling. Define the custom user before the first migration. Document [local setup](docs/local-setup.md). Check that the live health endpoint returns 200, then 503 during a database outage, then 200 after recovery.
- [x] **Day 3 — Store reports.** Added [models, constraints and indexes](docs/database-design.md). Verified a fresh migration, a Day 2 upgrade, ticket uniqueness, concurrent retries and foreign keys. Loading the [demo data](docs/local-setup.md#4-load-demo-data-optional) twice kept three tickets. A 50-metre search found the pothole and streetlight.
- [x] **Day 4 — Sign in and control access.** Added [email verification, browser sessions, logout, password reset, profile edits, staff invitations and rate limits](docs/api-design.md#accounts-and-reference-data). Tested all five roles, a second citizen, another department, ended assignments and concurrent code use. [Local mail](docs/local-setup.md#5-try-an-account) stays on the development machine. Native tokens remain separate and outside the browser API.
- [x] **Day 5 — File a report.** Added [submission and owner-only tracking](docs/api-design.md#submit-a-report) with a category, title, description, coordinates and up to three private photos. Tested invalid input, simultaneous retries, unique tickets, the first event, photo cleanup on failure and another citizen's access.
- [x] **Day 6 — Find the location.** Added a [local Leaflet map](docs/local-setup.md#7-try-the-map), optional GPS, a movable pin, manual coordinates, landmark search and ward matching. The [nearby API](docs/api-design.md#locations-and-nearby-reports) groups approved reports at approximate points. Tested filters, clustering, simulated GPS and denial, unknown and shared wards, map and lookup failures and public redaction. The map uses fictional streets and now passes the selected point to the Day 9 form.
- [x] **Day 7 — Route work.** Added the [staff queue](docs/local-setup.md#8-try-the-staff-queue), department suggestions, review, verification, priorities, deadlines and worker assignments. Tested [role limits](docs/api-design.md#staff-queue-and-routing), overdue filters, competing assignments and audit rollback. Another department could neither read nor reassign a ticket. Replaced workers lost access to the ticket and its photos.
- [x] **Day 8 — Track repairs.** Added [repair notes and photos, closure, reopening and feedback](docs/api-design.md#repairs-and-feedback), rejection reasons and private duplicate links. Tested two repair attempts, skipped steps, upload rollback, competing edits and opposite duplicate links. [Overdue reminders](docs/local-setup.md#8-try-the-staff-queue) run on demand in the staff queue. Scheduled checks remain for Day 13.

## Citizen experience and analysis

- [x] **Day 9 — Build the citizen website.** Connected the English and Tamil [resident pages](docs/local-setup.md#9-try-the-citizen-website) for accounts, reporting, map selection, private tracking, in-app updates, repairs, help and privacy. Checked keyboard navigation, 320 px layouts, notification ownership, photo review and a lost receipt retry in Chromium.
- [x] **Day 10 — Suggest a category.** Trained a small optional PyTorch model on original CC0 illustrations with separate training, validation and test splits. Recorded [the dataset, version and held-out metrics](docs/category-model.md). Checked manual reporting, corrections, private uploads and missing or damaged weights. Only synthetic drawings have been evaluated. Real photo accuracy is unknown.
- [ ] **Day 11 — Flag possible duplicates and urgency.** Compare location, category, time, text and images. Explain priority suggestions and allow overrides. Check nearby unrelated reports, a genuine duplicate and a serious hazard with no votes.
- [ ] **Day 12 — Make the site installable.** Add a manifest, icons, service worker and offline drafts. Test reconnect, retry, logout and account switching. Record which Android and iOS features were verified on devices.
- [ ] **Day 13 — Notify and measure.** Add in-app updates, background email, overdue checks and ward and department reports. Test delivery retries, access scopes, resolution times and feedback totals against known fixtures. Add exports if time permits.

## Release

- [ ] **Day 14 — Test the complete service.** Run unit, API, database, browser, privacy, upload, offline, AI fallback and load tests. Fix regressions, check the query plan for nearby searches and rehearse backup restoration. Record results and remaining risks.
- [ ] **Day 15 — Prepare the demo release.** Add Docker and CI, deployment and rollback steps, demo fixtures, a walkthrough and a short demo recording. Check HTTPS, private storage, PostgreSQL, Redis and workers in an approved environment. Run smoke tests before publishing a release. Record any missing hosting access or pending deployment steps.

Use synthetic reports throughout development. Keep credentials, uploads, training data and model weights out of Git.
