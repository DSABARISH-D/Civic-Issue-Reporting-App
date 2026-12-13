import pytest
from django.contrib.gis.geos import Point
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection

from accounts.models import User
from departments.models import Category, Department, Ward
from issues.models import Assignment, Issue, StatusHistory

pytestmark = pytest.mark.django_db


def test_demo_is_repeatable_and_preserves_edits():
    call_command("seed_demo")
    issue = Issue.objects.get(category__slug="streetlight")
    before = list(Issue.objects.order_by("id").values_list("id", "ticket_number"))
    issue.title = "Updated by the demo operator"
    issue.save()
    call_command("seed_demo")

    assert len(before) == 3
    assert (
        list(Issue.objects.order_by("id").values_list("id", "ticket_number")) == before
    )
    issue.refresh_from_db()
    assert issue.title == "Updated by the demo operator"
    assert issue.history.count() == issue.version == 5
    assert issue.history.last().status == issue.status
    assert StatusHistory.objects.count() == 7
    assert Assignment.objects.get().worker.department == issue.department
    assert Department.objects.count() == 6
    assert Category.objects.count() == 12
    assert Category.objects.get(slug="road_damage").name_ta == "சாலை சேதம்"
    assert Ward.objects.count() == 1
    assert User.objects.count() == 4
    assert all(not user.has_usable_password() for user in User.objects.all())
    assert not Issue.objects.filter(is_public=True).exists()


def test_disabled_demo_does_not_write(settings):
    settings.ALLOW_DEMO_DATA = False
    with pytest.raises(CommandError, match="development"):
        call_command("seed_demo")
    assert not Department.objects.exists()


def test_nearby_search_uses_metres_and_keeps_visibility_filters():
    call_command("seed_demo")
    centre = Point(77.2383, 11.5052, srid=4326)
    assert Ward.objects.get(boundary__covers=centre).code == "demo-central"
    assert not Ward.objects.filter(boundary__covers=Point(0, 0, srid=4326)).exists()
    nearby = Issue.objects.nearby(centre, 50)
    assert set(nearby.values_list("category__slug", flat=True)) == {
        "road_damage",
        "streetlight",
    }
    assert Issue.objects.nearby(centre, 10).get().category.slug == "road_damage"
    assert not Issue.objects.filter(is_public=True).nearby(centre, 50).exists()


def test_spatial_indexes_are_present():
    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT tablename, indexdef FROM pg_indexes
            WHERE schemaname = current_schema() AND indexdef LIKE '% USING gist %'
        """)
        indexes = dict(cursor.fetchall())
    assert "(location)" in indexes["issues_issue"]
    assert "(boundary)" in indexes["departments_ward"]
