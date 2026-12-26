"""Analytics: pure metric/CSV shaping, then scoped totals against fixtures."""

from datetime import timedelta

import pytest

from issues.analytics_core import (
    csv_cell,
    merge_groups,
    shape_metrics,
    summary_csv_rows,
)


def test_shape_metrics_derives_rates_and_hours():
    shaped = shape_metrics(
        {
            "total": 8,
            "open": 3,
            "resolved": 4,
            "rejected": 1,
            "duplicate": 0,
            "overdue": 2,
            "feedback_count": 3,
            "avg_rating": 4.333333,
            "avg_resolution": timedelta(hours=36, minutes=30),
        }
    )
    assert shaped == {
        "total": 8,
        "open": 3,
        "resolved": 4,
        "rejected": 1,
        "duplicate": 0,
        "overdue": 2,
        "feedback_count": 3,
        "avg_rating": 4.33,
        "avg_resolution_hours": 36.5,
        "resolution_rate": 0.5,
    }


def test_shape_metrics_empty_scope_has_no_fake_averages():
    shaped = shape_metrics({})
    assert shaped["total"] == 0
    assert shaped["avg_rating"] is None
    assert shaped["avg_resolution_hours"] is None
    assert shaped["resolution_rate"] is None


def test_merge_groups_zero_fills_and_keeps_reference_order():
    reference = [
        {"code": "roads", "name": "Roads"},
        {"code": "water", "name": "Water supply"},
        {"code": "unrouted", "name": "Unrouted"},
    ]
    rows = [
        {"code": "unrouted", "total": 2, "open": 2},
        {"code": "roads", "total": 5, "open": 1, "resolved": 4},
    ]
    merged = merge_groups(reference, rows, key="code")
    assert [row["code"] for row in merged] == ["roads", "water", "unrouted"]
    assert merged[1]["total"] == 0 and merged[1]["resolution_rate"] is None
    assert sum(row["total"] for row in merged) == 7


@pytest.mark.parametrize("value", ["=2+2", "+cmd", "-cmd", "@SUM(A1)", "\t=x"])
def test_csv_cell_neutralises_formula_prefixes(value):
    assert csv_cell(value) == "'" + value


def test_csv_cell_leaves_numbers_and_plain_text_alone():
    assert csv_cell(12) == 12
    assert csv_cell(0.5) == 0.5
    assert csv_cell("Roads") == "Roads"
    assert csv_cell(None) == ""


def test_summary_csv_rows_cover_every_section():
    empty = shape_metrics({})
    summary = {
        "overall": {**empty, "total": 1},
        "by_department": [{"code": "roads", "name": "=Roads", **empty}],
        "by_ward": [{"code": "unknown", "name": "Unknown ward", **empty}],
        "by_category": [],
        "by_status": [],
        "by_priority": [],
    }
    rows = summary_csv_rows(summary)
    assert [row["section"] for row in rows] == [
        "overall",
        "by_department",
        "by_ward",
    ]
    assert rows[0]["total"] == 1
    assert rows[1]["name"] == "'=Roads"
    assert rows[1]["avg_rating"] == ""


# --- Database tests: scoped totals against the known demo fixtures. ---
# These need PostGIS/GDAL, so they run in CI; the pure tests above run
# anywhere. Demo seed (queue=True) creates four reports in Demo Central:
# streetlight (electrical, in progress), road_damage, water_leakage and
# traffic (all unrouted; traffic is overdue).

SUMMARY = "/api/v1/analytics/summary/"
EXPORT = "/api/v1/analytics/export.csv"


@pytest.fixture
def demo(db):
    from django.core.management import call_command

    call_command("seed_demo", queue=True)


def login(alias):
    from django.test import Client

    from accounts.models import User

    client = Client()
    client.force_login(User.objects.get(email=f"{alias}@example.test"))
    return client


def group(payload, section, code):
    return next(row for row in payload[section] if row["code"] == code)


@pytest.mark.django_db
def test_admin_totals_match_fixtures(demo):
    response = login("municipal_admin").get(SUMMARY)
    assert response.status_code == 200
    assert "no-store" in response["Cache-Control"]
    payload = response.json()
    assert payload["overall"]["total"] == 4
    assert payload["overall"]["open"] == 4
    assert payload["overall"]["overdue"] == 1
    assert payload["overall"]["resolved"] == 0
    assert payload["overall"]["avg_resolution_hours"] is None
    assert group(payload, "by_department", "electrical")["total"] == 1
    assert group(payload, "by_department", "unrouted")["total"] == 3
    assert group(payload, "by_department", "roads")["total"] == 0
    assert group(payload, "by_ward", "demo-central")["total"] == 4
    assert group(payload, "by_ward", "unknown")["total"] == 0
    assert group(payload, "by_category", "traffic")["overdue"] == 1
    assert group(payload, "by_status", "in_progress")["total"] == 1
    for section in ("by_department", "by_ward", "by_category", "by_status"):
        assert sum(row["total"] for row in payload[section]) == 4


@pytest.mark.django_db
def test_officer_sees_only_own_department(demo):
    officer = login("officer")  # electrical
    payload = officer.get(SUMMARY).json()
    assert payload["overall"]["total"] == 1
    assert [row["code"] for row in payload["by_department"]] == ["electrical"]
    # Ward totals are scoped too: no leak of other departments' workload.
    assert group(payload, "by_ward", "demo-central")["total"] == 1
    assert officer.get(SUMMARY, {"department": "electrical"}).status_code == 200
    assert officer.get(SUMMARY, {"department": "roads"}).status_code == 403
    assert officer.get(SUMMARY, {"department": "unrouted"}).status_code == 403
    assert officer.get(EXPORT, {"department": "roads"}).status_code == 403


@pytest.mark.django_db
def test_citizen_worker_and_visitor_get_no_analytics(demo):
    from django.test import Client

    assert login("citizen").get(SUMMARY).status_code == 403
    assert login("worker").get(SUMMARY).status_code == 403
    assert login("citizen").get(EXPORT).status_code == 403
    assert Client().get(SUMMARY).status_code == 403


@pytest.mark.django_db
def test_resolution_time_and_feedback_totals(demo):
    from accounts.models import User
    from issues.models import Feedback, Issue, Status

    issue = Issue.objects.get(category__slug="streetlight")
    Issue.objects.filter(pk=issue.pk).update(
        status=Status.CLOSED,
        resolved_at=issue.created_at + timedelta(hours=48),
    )
    Feedback.objects.create(
        issue=issue,
        reporter=User.objects.get(email="citizen@example.test"),
        rating=4,
    )
    payload = login("municipal_admin").get(SUMMARY).json()
    assert payload["overall"]["resolved"] == 1
    assert payload["overall"]["avg_resolution_hours"] == 48.0
    assert payload["overall"]["feedback_count"] == 1
    assert payload["overall"]["avg_rating"] == 4.0
    assert payload["overall"]["resolution_rate"] == 0.25
    electrical = group(payload, "by_department", "electrical")
    assert electrical["avg_resolution_hours"] == 48.0


@pytest.mark.django_db
def test_date_and_department_filters(demo):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from issues.models import Issue

    ist = ZoneInfo("Asia/Kolkata")
    Issue.objects.filter(category__slug="streetlight").update(
        created_at=datetime(2026, 12, 20, 10, 0, tzinfo=ist)
    )
    Issue.objects.exclude(category__slug="streetlight").update(
        created_at=datetime(2026, 12, 22, 10, 0, tzinfo=ist)
    )
    admin = login("municipal_admin")
    payload = admin.get(SUMMARY, {"date_from": "2026-12-21"}).json()
    assert payload["overall"]["total"] == 3
    payload = admin.get(SUMMARY, {"date_to": "2026-12-20"}).json()
    assert payload["overall"]["total"] == 1  # end date is inclusive
    payload = admin.get(SUMMARY, {"department": "unrouted"}).json()
    assert payload["overall"]["total"] == 3
    payload = admin.get(SUMMARY, {"ward": "unknown"}).json()
    assert payload["overall"]["total"] == 0
    assert admin.get(
        SUMMARY, {"date_from": "2026-12-22", "date_to": "2026-12-21"}
    ).status_code == 400
    assert admin.get(
        SUMMARY, {"date_from": "2025-01-01", "date_to": "2026-12-31"}
    ).status_code == 400
    assert admin.get(SUMMARY, {"reporter": "citizen"}).status_code == 400


@pytest.mark.django_db
def test_csv_export_matches_summary_scope(demo):
    import csv
    import io

    response = login("municipal_admin").get(EXPORT)
    assert response.status_code == 200
    assert response["Content-Type"].startswith("text/csv")
    assert "attachment" in response["Content-Disposition"]
    rows = list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"))))
    overall = next(row for row in rows if row["section"] == "overall")
    assert overall["total"] == "4" and overall["overdue"] == "1"
    departments = {row["code"] for row in rows if row["section"] == "by_department"}
    assert {"electrical", "roads", "unrouted"} <= departments

    officer_rows = list(
        csv.DictReader(
            io.StringIO(login("officer").get(EXPORT).content.decode("utf-8-sig"))
        )
    )
    officer_departments = {
        row["code"] for row in officer_rows if row["section"] == "by_department"
    }
    assert officer_departments == {"electrical"}
    assert next(r for r in officer_rows if r["section"] == "overall")["total"] == "1"
