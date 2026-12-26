# Performance notes

- **Indexes:** queue/analytics filters use `department_queue`,
  `status_recent`, `category_status`, `ward_status`, `resolved_recent`
  and the partial `open_deadlines`; nearby search uses the PostGIS GiST
  index on the location point. Verify with `EXPLAIN ANALYZE` in CI once
  seed data exists there (Day 9) — the nearby-query plan is recorded
  then, not guessed now.
- **Pagination:** API lists cap at 100/page (default 20); queue,
  duplicates and analytics are all bounded.
- **N+1:** queue, citizen, staff, duplicate and notification queries use
  `select_related`/`prefetch_related` and subquery annotations.
- **Caching:** only public category reference data (5 min, local memory).
  Account, ticket and notification data are never cached. Static assets
  get `Cache-Control: public, max-age=86400, stale-while-revalidate`.
- **Connections:** `CONN_MAX_AGE=60` with health checks, sized for
  Neon/Render free connection budgets. Responses are gzipped.
- **Slow requests:** the request middleware logs a `slow_request`
  warning at >= 1s with route name (never raw URLs/query strings).
  `CIVIC_DB_LOG_LEVEL=DEBUG` shows SQL locally.
- **Health:** `GET /api/v1/health/` checks PostGIS and returns 503 when
  the database is unreachable.
- **Load test:** deferred to CI/deployment smoke tests (Day 9-10); no
  load numbers are claimed before they are measured.
