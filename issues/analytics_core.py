"""Pure analytics shaping: metrics, group merging and CSV rows.

No Django imports, so these rules unit-test without a database or GDAL
(the same split as issues/urgency.py). issues/analytics.py owns the
queries and scope rules and re-exports these helpers.
"""

from datetime import timedelta


def shape_metrics(row):
    """Turn one aggregate row into JSON-ready numbers (pure, unit-tested)."""
    total = row.get("total") or 0
    resolved = row.get("resolved") or 0
    rating = row.get("avg_rating")
    resolution = row.get("avg_resolution")
    if isinstance(resolution, timedelta):
        resolution_hours = round(resolution.total_seconds() / 3600, 2)
    elif resolution is None:
        resolution_hours = None
    else:  # pragma: no cover - some backends return seconds as a number
        resolution_hours = round(float(resolution) / 3600, 2)
    return {
        "total": total,
        "open": row.get("open") or 0,
        "resolved": resolved,
        "rejected": row.get("rejected") or 0,
        "duplicate": row.get("duplicate") or 0,
        "overdue": row.get("overdue") or 0,
        "feedback_count": row.get("feedback_count") or 0,
        "avg_rating": round(float(rating), 2) if rating is not None else None,
        "avg_resolution_hours": resolution_hours,
        "resolution_rate": round(resolved / total, 4) if total else None,
    }


def merge_groups(reference, rows, *, key):
    """Attach metrics to every reference entry, zero-filling missing groups.

    ``reference`` is a list of ``{"code": ..., "name": ...}`` dicts in display
    order; ``rows`` are aggregate dicts carrying the same code under ``key``.
    Group totals therefore always add up to the overall total.
    """
    by_code = {row[key]: row for row in rows}
    return [
        {**entry, **shape_metrics(by_code.get(entry["code"], {}))}
        for entry in reference
    ]


CSV_COLUMNS = (
    "section",
    "code",
    "name",
    "total",
    "open",
    "resolved",
    "rejected",
    "duplicate",
    "overdue",
    "feedback_count",
    "avg_rating",
    "avg_resolution_hours",
    "resolution_rate",
)


def csv_cell(value):
    """Neutralise spreadsheet formula injection in text cells.

    Department, ward and category names are staff-entered text; a name
    starting with =, +, - or @ must open as text, never as a formula.
    """
    if value is None:
        return ""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def summary_csv_rows(summary):
    """Flatten a summary payload into CSV rows (pure, unit-tested)."""
    rows = [
        {
            "section": "overall",
            "code": "all",
            "name": "All reports in scope",
            **summary["overall"],
        }
    ]
    for section in (
        "by_department",
        "by_ward",
        "by_category",
        "by_status",
        "by_priority",
    ):
        for entry in summary[section]:
            rows.append({"section": section, **entry})
    return [
        {column: csv_cell(row.get(column)) for column in CSV_COLUMNS} for row in rows
    ]
