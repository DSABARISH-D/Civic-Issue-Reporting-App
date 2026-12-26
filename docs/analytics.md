# Analytics

Ward and department summaries for municipal staff, with a CSV export.
Aggregates only: no report text, reporter details, addresses or
coordinates ever leave through these endpoints.

## Endpoints

| Method | Path | Who |
| --- | --- | --- |
| GET | `/api/v1/analytics/summary/` | Municipal administrator (all reports) or department officer (own department only) |
| GET | `/api/v1/analytics/export.csv` | Same scope as the summary, as a CSV download |

Citizens, field workers, super admins and visitors get 403. A worker's
visibility is limited to current assignments, which is narrower than a
department summary, so workers are excluded rather than shown a partial
department picture. Responses are never cached. Limits: 60 summary and
30 export requests per client address per ten minutes.

## Filters

All optional, combined with AND. Unknown parameters are rejected (400).

| Parameter | Meaning |
| --- | --- |
| `department` | Department code, or `unrouted` for reports with no department (administrators only) |
| `ward` | Ward code, or `unknown` for reports with no matched ward |
| `date_from` | First submission date, `YYYY-MM-DD`, Asia/Kolkata |
| `date_to` | Last submission date, inclusive; range at most 366 days |

An officer asking for any department other than their own — including
`unrouted` — gets 403 instead of silently receiving a different scope.
An officer's ward, category, status and priority breakdowns are also
limited to their department, so ward totals cannot leak another
department's workload.

## What the numbers mean

Every section (`overall`, `by_department`, `by_ward`, `by_category`,
`by_status`, `by_priority`) carries the same metrics, and each section's
totals add up to the overall total. Departments, wards and categories
with no reports in scope appear with zeros; reports without a department
or ward appear under `unrouted` / `unknown`.

| Metric | Meaning |
| --- | --- |
| `total` | Reports submitted in the filtered period |
| `open` | Currently submitted, under review, verified, assigned or in progress |
| `resolved` | Currently resolved or closed |
| `rejected` / `duplicate` | Currently in that status |
| `overdue` | Open with a deadline in the past |
| `feedback_count` / `avg_rating` | Resident ratings (1–5) on these reports; average is `null` with no ratings |
| `avg_resolution_hours` | Mean time from submission to `resolved_at`; `null` when nothing is resolved. Reopened reports have no `resolved_at` and do not count |
| `resolution_rate` | `resolved / total`, `null` when total is zero |

Status counts describe the reports' current status, not their status
during the period: a report submitted in December and resolved in
January counts as resolved in a December query.

## CSV export

One flat table with a `section` column (`overall`, `by_department`,
`by_ward`, `by_category`, `by_status`, `by_priority`) and the same
metrics as the JSON summary. There are no report-level rows. Text cells
that would open as spreadsheet formulas (starting with `=`, `+`, `-`,
`@`) are prefixed with an apostrophe, because department, ward and
category names are staff-entered text.
