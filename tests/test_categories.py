import csv
from collections import Counter
from hashlib import sha256
from io import BytesIO
from unittest.mock import patch
from uuid import uuid4

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.urls import reverse
from PIL import Image

from accounts.models import User
from ai_engine.models import AIAnalysis
from ai_engine.samples import LABELS, SPLITS, make_dataset
from departments.models import Category
from issues.models import Issue, IssueImage

pytestmark = pytest.mark.django_db
PREDICTION = {
    "category": "road_damage",
    "model_version": "test-only",
    "confidence": 0.91,
}


def photo(colour="navy"):
    stream = BytesIO()
    exif = Image.Exif()
    exif[315] = "Synthetic metadata"
    Image.new("RGB", (10, 12), colour).save(stream, "PNG", exif=exif)
    return SimpleUploadedFile("private.png", stream.getvalue(), "image/png")


@pytest.fixture
def citizen(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "uploads"
    settings.CIVIC_CATEGORY_MODEL = ""
    Category.objects.create(
        slug="road_damage", name_en="Road damage", name_ta="சாலை சேதம்"
    )
    Category.objects.create(slug="other", name_en="Other", name_ta="மற்றவை")
    client = Client(enforce_csrf_checks=True)
    client.force_login(User.objects.create_user("resident@example.test"))
    client.defaults["HTTP_X_CSRFTOKEN"] = client.get(reverse("csrf")).json()[
        "csrfToken"
    ]
    return client


def classify(client):
    return client.post(reverse("suggest-category"), {"photo": photo()})


def submit(client, category, hint, *, colour="navy", key=None):
    data = {
        "title": "Synthetic report",
        "description": "A sample problem on the demo street",
        "latitude": 11.51,
        "longitude": 77.24,
        "category": category,
        "category_hint": hint,
        "images": [photo(colour)],
    }
    return client.post(
        reverse("submit-report"), data, HTTP_IDEMPOTENCY_KEY=str(key or uuid4())
    )


def test_synthetic_splits_have_distinct_sources_and_hashes(tmp_path):
    root = make_dataset(tmp_path)
    with (root / "manifest.csv").open(encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    assert Counter((row["label"], row["split"]) for row in rows) == {
        (label, split): size for label in LABELS for split, size in SPLITS.items()
    }
    for key in ("source", "sha256", "path"):
        assert len({row[key] for row in rows}) == len(rows)
    for row in rows:
        assert row["license"] == "CC0-1.0"
        assert row["sha256"] == sha256((root / row["path"]).read_bytes()).hexdigest()


def test_classification_requires_citizen_and_csrf(citizen):
    assert classify(Client()).status_code == 403
    citizen.defaults.clear()
    assert classify(citizen).status_code == 403
    staff = Client()
    staff.force_login(
        User.objects.create_user("staff@example.test", role=User.Role.ADMIN)
    )
    assert classify(staff).status_code == 403


def test_validate_a_single_image_before_inference(citizen):
    url = reverse("suggest-category")
    bad = SimpleUploadedFile("invalid.png", b"invalid", "image/png")
    large = SimpleUploadedFile("large.png", bytes(5 * 1024**2 + 1), "image/png")
    with patch("ai_engine.views.suggest") as predict:
        for data in (
            {},
            {"photo": bad},
            {"photo": [photo(), photo()]},
            {"photo": photo(), "title": "private"},
        ):
            assert citizen.post(url, data).status_code == 400
        assert citizen.post(url, {"photo": large}).status_code == 413
        assert citizen.post(url, {}, content_type="application/json").status_code == 415
        predict.assert_not_called()


def test_suggestion_is_private_and_uses_a_clean_image(citizen, settings, caplog):
    with patch("ai_engine.views.suggest", return_value=PREDICTION) as predict:
        response = classify(citizen)
    assert response.status_code == 200
    assert "no-store" in response["Cache-Control"]
    assert response.json()["suggestion"] == PREDICTION
    assert response.json()["category_hint"] not in caplog.text
    with Image.open(BytesIO(predict.call_args.args[0])) as cleaned:
        assert cleaned.format == "JPEG" and not cleaned.getexif()
    assert "private.png" not in caplog.text
    assert not settings.MEDIA_ROOT.exists()
    assert not Issue.objects.exists() and not IssueImage.objects.exists()
    assert not AIAnalysis.objects.exists()


def test_model_off_missing_or_unknown_category_keeps_manual_reporting(
    citizen, settings, tmp_path
):
    assert b'id="suggest"' not in citizen.get(reverse("report-page")).content
    assert classify(citizen).json() == {"suggestion": None}
    settings.CIVIC_CATEGORY_MODEL = str(tmp_path / "missing.pt")
    assert classify(citizen).json() == {"suggestion": None}
    with patch(
        "ai_engine.views.suggest", return_value=PREDICTION | {"category": "missing"}
    ):
        assert classify(citizen).json() == {"suggestion": None}
    assert submit(citizen, "other", "").status_code == 201
    assert not AIAnalysis.objects.exists()


def test_missing_ml_library_keeps_the_form_usable(citizen, settings, tmp_path):
    path = tmp_path / "demo.pt"
    path.touch()
    settings.CIVIC_CATEGORY_MODEL = path
    with patch.dict("sys.modules", {"ai_engine.network": None}):
        assert classify(citizen).json() == {"suggestion": None}
        assert submit(citizen, "road_damage", "").status_code == 201


def test_suggestion_limit_does_not_stop_a_report(citizen):
    for _ in range(30):
        assert classify(citizen).status_code == 200
    response = classify(citizen)
    assert response.status_code == 429
    assert int(response["Retry-After"]) > 0
    assert submit(citizen, "other", "").status_code == 201


@pytest.mark.parametrize(
    "category, decision", [("road_damage", "accepted"), ("other", "rejected")]
)
def test_resident_choice_wins_and_retry_records_it_once(citizen, category, decision):
    with patch("ai_engine.views.suggest", return_value=PREDICTION):
        hint = classify(citizen).json()["category_hint"]
    key = uuid4()
    assert submit(citizen, category, hint, key=key).status_code == 201
    assert submit(citizen, category, "", key=key).status_code == 200
    issue = Issue.objects.get()
    assert issue.category.slug == category
    assert issue.department_id is None
    analysis = issue.analyses.get()
    assert analysis.task == "category" and analysis.decision == decision
    assert analysis.model_version == "test-only"
    assert analysis.suggestion == {"category": "road_damage"}
    assert float(analysis.confidence) == 0.91


@pytest.mark.parametrize("change", ["tamper", "photo", "user", "expire"])
def test_invalid_hint_is_ignored_without_blocking_the_report(citizen, change):
    with patch("ai_engine.views.suggest", return_value=PREDICTION):
        hint = classify(citizen).json()["category_hint"]
    if change == "tamper":
        hint += "x"
    if change == "user":
        citizen = Client()
        citizen.force_login(User.objects.create_user("second@example.test"))
    if change == "expire":
        with patch("django.core.signing.time.time", return_value=1):
            with patch("ai_engine.views.suggest", return_value=PREDICTION):
                hint = classify(citizen).json()["category_hint"]
    colour = "red" if change == "photo" else "navy"
    assert submit(citizen, "other", hint, colour=colour).status_code == 201
    assert Issue.objects.get().category.slug == "other"
    assert not AIAnalysis.objects.exists()
