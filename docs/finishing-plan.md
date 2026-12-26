# CivicConnect finishing plan — 10 days

Original roadmap Days 1–10 are complete (commit `0825427`). This plan splits
the remaining roadmap Days 11–15 into ten smaller, testable days.
Work runs daily at 2:00 AM IST. Every day ends with tests passing, a commit,
and a short report. Nothing is marked done without evidence.

| Day | Date | Work | Done when |
| --- | --- | --- | --- |
| 1 | Wed 23 Dec 2026 | Duplicate detection core: explainable scoring (location, category, text, time, photo checksum) + staff-only `POST /api/v1/ai/duplicates/` endpoint | Scoring unit tests + endpoint test pass; citizens get 403 |
| 2 | Thu 24 Dec 2026 | Urgency suggestions: explainable priority score (category risk, votes, age, overdue, duplicates) + staff override in queue UI | Hazard with no votes scores high; override keeps audit trail |
| 3 | Fri 25 Dec 2026 | PWA: manifest, icons, service worker, install prompt, offline fallback page | Done early 24 Dec: manifest/icons/SW/offline page + tests; Lighthouse/device check still pending |
| 4 | Sat 26 Dec 2026 | Offline drafts: save report draft locally, queue submission, retry on reconnect, account-switch safety | Done early 24 Dec in 7 commits: account-scoped autosave/restore, offline queue + same-key retry, logout clears drafts, tests |
| 5 | Sun 27 Dec 2026 | Notifications: background email outbox with retries, scheduled overdue checks/escalation | Done 25 Dec 2026: durable email outbox (claim, backoff, dead-letter), HTTPS email API backend for Render free (no SMTP), overdue escalation at 24/72h, idempotent jobs; see docs/notifications.md. Email stays off until a provider key is configured |
| 6 | Mon 28 Dec 2026 | Analytics: ward/department summary API + CSV export with scoped permissions | Done early 26 Dec 2026: `GET /api/v1/analytics/summary/` + `export.csv`, admin sees all, officer only own department (403 otherwise), date/department/ward filters, resolution-time and feedback totals; see docs/analytics.md. Pure shaping tests pass locally; DB fixture tests await CI (no PostGIS/GDAL on the VM) |
| 7 | Tue 29 Dec 2026 | Security pass: headers, rate limits, upload checks, dependency audit, privacy review of every endpoint | Done early 26 Dec 2026: strict CSP/headers, rate limits on submission/map/actions, trusted-proxy IP handling, upload caps, 10-char passwords, photo no-store, pip-audit (1 Pillow CVE, not exploitable here, no fix yet); see docs/security.md. Schedule shifts: Day 8 on 27 Dec, Day 9 on 28 Dec, Day 10 deployment 29 Dec, buffer 30 Dec-1 Jan |
| 8 | Wed 30 Dec 2026 | Performance + resilience: nearby-query plan, indexes, load test, backup/restore rehearsal | Done early 26 Dec 2026 in 7 commits: analytics/queue indexes, category reference cache, gzip + connection reuse, static caching + slow-request log, pg_dump backup/restore scripts (docs/backup.md); EXPLAIN/load/restore rehearsal in CI Day 9. Schedule shifts: Day 9 on 27 Dec, Day 10 deployment 28 Dec, buffer 29 Dec-1 Jan |
| 9 | Thu 31 Dec 2026 | Docker + CI: production Dockerfile, compose with PostGIS/Redis/worker, GitHub Actions test pipeline | Done early 26 Dec 2026 in 7 commits: production Dockerfile (GDAL, gunicorn, non-root), DATABASE_URL/WhiteNoise, render.yaml (free tier + Neon), GitHub Actions CI with PostGIS full suite + image build; see docs/deployment.md. CI result verified after push; Day 10 deployment next, needs free Render + Neon accounts |
| 10 | Fri 1 Jan 2027 | Deployment + release: production settings, HTTPS, static/media storage, smoke tests, demo walkthrough, final docs | Live URL passes smoke tests; rollback steps documented |

## Rules for every day

- Synthetic data only. No credentials, uploads or model weights in Git.
- Run the full test suite (or the closest available subset, stated plainly)
  plus `ruff check` before committing.
- Commit with a clear message; push when GitHub write access allows.
- Report what was done, test evidence, commit SHA and any blocker.
- AI suggestions never auto-close, auto-merge or auto-reprioritise a report;
  a human staff member always decides.
