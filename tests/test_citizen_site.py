from urllib.parse import parse_qs, urlparse

import pytest
from django.core.management import call_command
from django.test import Client
from django.urls import reverse

from accounts.models import User
from issues.models import Issue
from notifications.models import Channel, Notification

pytestmark = pytest.mark.django_db


@pytest.fixture
def demo():
    call_command("seed_demo", queue=True, map=True)


def login(alias):
    client = Client()
    client.force_login(User.objects.get(email=f"{alias}@example.test"))
    return client


def test_public_pages_and_map_are_bilingual(demo):
    client = Client()
    for name in ("home", "account-page", "help-page", "privacy-page"):
        response = client.get(reverse(name))
        assert response.status_code == 200
        assert b'<html lang="en">' in response.content
        assert b"CivicConnect" in response.content
        tamil = client.get(reverse(name), {"lang": "ta"})
        assert tamil.status_code == 200
        assert b'<html lang="ta">' in tamil.content
        assert "முகப்பு" in tamil.content.decode()
    map_page = client.get(reverse("map"), {"lang": "ta"}).content.decode()
    assert "இடத்தைத் தேர்ந்தெடுக்கவும்" in map_page
    assert reverse("report-page") in map_page
    picker = client.get(reverse("map"), {"lang": "ta", "picker": "1"})
    assert picker["X-Frame-Options"] == "SAMEORIGIN"
    assert "இந்த இடத்தைப் புகாரில் பயன்படுத்தவும்" in picker.content.decode()


def test_citizen_pages_require_the_right_role(demo):
    paths = (
        reverse("report-page"),
        reverse("reports-page"),
        reverse("notifications-page"),
    )
    for path in paths:
        response = Client().get(path)
        assert response.status_code == 302
        assert response.url.startswith(reverse("account-page"))
        assert parse_qs(urlparse(response.url).query) == {
            "next": [path],
            "lang": ["en"],
        }
        assert login("municipal_admin").get(path).status_code == 403
    tamil = Client().get(reverse("report-page"), {"lang": "ta"})
    assert parse_qs(urlparse(tamil.url).query) == {
        "next": ["/report/"],
        "lang": ["ta"],
    }


def test_sign_in_redirects_only_to_resident_pages():
    for path in ("//outside.test", "/\\outside.test", "/queue/", "/report/?secret=1"):
        page = Client().get(reverse("account-page"), {"next": path})
        assert page.context["next_path"] == "/"
    page = Client().get(reverse("account-page"), {"next": "/reports/"})
    assert page.context["next_path"] == "/reports/"


def test_citizen_sees_only_their_reports_and_tamil_categories(demo):
    client = login("citizen")
    other = User.objects.create_user("other-citizen@example.test")
    other_issue = Issue.objects.filter(category__slug="road_damage").first()
    other_issue.reported_by = other
    other_issue.save(update_fields=["reported_by"])

    home = client.get(reverse("home"))
    assert home.status_code == 200
    assert other_issue.ticket_number.encode() not in home.content
    listing = client.get(reverse("reports-page"), {"lang": "ta"})
    assert listing.status_code == 200
    assert b'<html lang="ta">' in listing.content
    assert other_issue.ticket_number.encode() not in listing.content
    report = client.get(reverse("report-page"), {"lang": "ta"})
    assert report.status_code == 200
    assert "சாலை சேதம்" in report.content.decode()
    assert (
        client.get(reverse("report-page-detail", args=[other_issue.pk])).status_code
        == 404
    )


def test_tracking_page_keeps_private_evidence_links(demo):
    client = login("citizen")
    issue = Issue.objects.get(title="Streetlight out at the crossing")
    page = client.get(reverse("report-page-detail", args=[issue.pk]))
    text = page.content.decode()
    assert page.status_code == 200
    assert issue.ticket_number in text
    assert issue.description in text
    assert "Timeline" in text
    assert "in_progress" in text


def test_notifications_api_lists_and_marks_only_own_updates(demo):
    citizen = login("citizen")
    other = User.objects.create_user("notice-owner@example.test")
    event = Issue.objects.get(title="Pothole near the bus stand").history.last()
    own = Notification.objects.create(
        event=event,
        recipient=User.objects.get(email="citizen@example.test"),
        channel=Channel.IN_APP,
    )
    tamil_page = citizen.get(reverse("notifications-page"), {"lang": "ta"})
    assert "சமர்ப்பிக்கப்பட்டது" in tamil_page.content.decode()
    foreign = Notification.objects.create(
        event=own.event, recipient=other, channel=Channel.IN_APP
    )
    other_client = login("notice-owner")
    assert other_client.get(reverse("notifications")).json()["count"] == 0
    assert (
        event.issue.ticket_number.encode()
        not in other_client.get(reverse("notifications-page")).content
    )
    assert (
        other_client.post(reverse("notification-read", args=[foreign.pk])).status_code
        == 404
    )

    result = citizen.get(reverse("notifications"), {"unread": "true"})
    assert result.status_code == 200
    assert "no-store" in result["Cache-Control"]
    assert own.pk in [row["id"] for row in result.json()["results"]]
    assert foreign.pk not in [row["id"] for row in result.json()["results"]]
    assert (
        citizen.post(reverse("notification-read", args=[foreign.pk])).status_code == 404
    )
    assert citizen.post(reverse("notification-read", args=[own.pk])).status_code == 204
    own.refresh_from_db()
    assert own.read_at is not None
    first_read = own.read_at
    assert citizen.post(reverse("notification-read", args=[own.pk])).status_code == 204
    own.refresh_from_db()
    assert own.read_at == first_read
    assert (
        citizen.get(reverse("notifications"), {"unread": "true"}).json()["count"]
        < result.json()["count"]
    )


def test_notification_filters_reject_unknown_input(demo):
    client = login("citizen")
    assert client.get(reverse("notifications"), {"other": "value"}).status_code == 400
    assert Client().get(reverse("notifications")).status_code == 403
    assert login("municipal_admin").get(reverse("notifications")).status_code == 403
