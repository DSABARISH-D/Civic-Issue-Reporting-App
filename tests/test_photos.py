from hashlib import sha256
from io import BytesIO
from unittest.mock import patch
from uuid import uuid4

import pytest
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import OperationalError
from django.test import Client
from django.urls import reverse
from PIL import Image

from accounts.models import User
from departments.models import Category
from issues.models import Issue, IssueImage, StatusHistory
from notifications.models import Notification

pytestmark = pytest.mark.django_db


@pytest.fixture
def browser(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    Category.objects.create(slug="traffic", name_en="Traffic", name_ta="போக்குவரத்து")
    browser = Client(enforce_csrf_checks=True)
    browser.force_login(User.objects.create_user("photos@example.test"))
    browser.defaults["HTTP_X_CSRFTOKEN"] = browser.get(reverse("csrf")).json()[
        "csrfToken"
    ]
    return browser


def photo(fmt="JPEG", colour="red", size=(12, 8)):
    buf = BytesIO()
    with Image.new("RGB", size, colour) as image:
        exif = Image.Exif()
        exif[315] = "Private test metadata"
        exif[274] = 6
        image.save(buf, fmt, exif=exif)
    return SimpleUploadedFile(
        "private-name." + fmt.lower(), buf.getvalue(), "image/" + fmt.lower()
    )


def upload(browser, photos, key=None):
    return browser.post(
        reverse("submit-report"),
        {
            "title": "Traffic sign missing",
            "description": "Missing at the crossing.",
            "latitude": "11.5052",
            "longitude": "77.2383",
            "category": "traffic",
            "images": photos,
        },
        HTTP_IDEMPOTENCY_KEY=str(key or uuid4()),
    )


@pytest.mark.parametrize("accept", ["*/*", "image/jpeg", "image/*"])
def test_three_formats_are_private_and_metadata_is_removed(browser, tmp_path, accept):
    response = upload(browser, [photo(), photo("PNG"), photo("WEBP")])
    assert response.status_code == 201
    issue = Issue.objects.get()
    detail = browser.get(response["Location"]).json()
    assert len(detail["images"]) == 3
    other = Client()
    other.force_login(User.objects.create_user("second@example.test"))
    for image, url in zip(issue.images.all(), detail["images"], strict=True):
        assert image.object_key not in url and "private-name" not in image.object_key
        assert str(tmp_path) not in url
        denied = other.get(url, HTTP_ACCEPT=accept)
        assert denied.status_code == 404 and denied.json()["code"] == "not_found"
        assert Client().get(url, HTTP_ACCEPT=accept).status_code == 403
        assert browser.get("/media/" + image.object_key).status_code == 404

        result = browser.get(url, HTTP_ACCEPT=accept)
        assert result.status_code == 200 and "no-store" in result["Cache-Control"]
        assert result["Content-Type"] == image.content_type == "image/jpeg"
        assert image.object_key.split("/")[-1] not in result["Content-Disposition"]
        content = b"".join(result.streaming_content)
        assert b"Private test metadata" not in content
        assert sha256(content).hexdigest() == image.checksum
        assert len(content) == image.byte_count
        with Image.open(BytesIO(content)) as clean:
            clean.load()
            assert clean.size == (8, 12)
            assert not clean.getexif()


def test_changed_photo_conflicts_and_replays_leave_one_file(browser, tmp_path):
    key = uuid4()
    original = upload(browser, [photo()], key)
    replay = upload(browser, [photo()], key)
    assert replay.status_code == 200 and replay.json() == original.json()
    assert upload(browser, [photo(colour="blue")], key).status_code == 409
    assert IssueImage.objects.count() == 1
    assert len(list(tmp_path.rglob("*.jpg"))) == 1
    default_storage.delete(IssueImage.objects.get().object_key)
    assert browser.get(original["Location"] + "images/1/").status_code == 404


def test_bad_files_or_too_many_photos_leave_no_ticket(browser, tmp_path):
    disguised = photo("PNG")
    disguised.content_type = "image/jpeg"
    for files in [
        [photo(), SimpleUploadedFile("fake.jpg", b"invalid", "image/jpeg")],
        [disguised],
        [SimpleUploadedFile("text.txt", b"plain text", "text/plain")],
        [photo() for _ in range(4)],
    ]:
        result = upload(browser, files)
        assert result.status_code == 400
        assert "images" in result.json()["fields"]
    assert not Issue.objects.exists() and not list(tmp_path.iterdir())


def test_photo_limits_are_checked_before_decoding(browser):
    too_many_bytes = SimpleUploadedFile(
        "large.jpg", b"a" * (5 * 1024 * 1024 + 1), "image/jpeg"
    )
    too_many_pixels = photo(size=(4001, 4000))
    for file in [too_many_bytes, too_many_pixels]:
        result = upload(browser, [file])
        assert result.status_code == 413
        assert result.json()["code"] == "upload_too_large"
    assert not Issue.objects.exists()


def test_storage_outage_cleans_partial_files_and_allows_retry(browser, tmp_path):
    key = uuid4()
    save = default_storage.save

    def fail_second_write(name, data):
        stored = save(name, data)
        if IssueImage.objects.exists():
            raise OSError("private storage details")
        return stored

    with patch.object(default_storage, "save", side_effect=fail_second_write):
        response = upload(browser, [photo(), photo()], key)
    assert response.status_code == 503
    assert response.json()["code"] == "photo_unavailable"
    assert b"private storage details" not in response.content
    assert not Issue.objects.exists() and not IssueImage.objects.exists()
    assert not list(tmp_path.rglob("*.jpg"))
    assert upload(browser, [photo(), photo()], key).status_code == 201


def test_database_failure_rolls_back_ticket_history_and_files(browser, tmp_path):
    with patch.object(
        Notification.objects, "create", side_effect=OperationalError("private")
    ):
        response = upload(browser, [photo()])
    assert response.status_code == 503
    assert response.json()["code"] == "not_ready"
    assert b"private" not in response.content
    assert not Issue.objects.exists()
    assert not StatusHistory.objects.exists() and not IssueImage.objects.exists()
    assert not list(tmp_path.rglob("*.jpg"))
