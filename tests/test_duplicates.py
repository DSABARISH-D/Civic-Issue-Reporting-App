"""Duplicate scoring (pure) and the staff endpoint (database)."""

import uuid

import pytest

from issues.duplicates import haversine_m, score_pair, text_similarity, tokenize


def test_tokenize_drops_stopwords_and_short_words():
    assert tokenize("The pothole is near the bus stop!") == {
        "pothole",
        "bus",
        "stop",
    }


def test_text_similarity_bounds():
    assert text_similarity("big pothole road", "big pothole road") == 1.0
    assert text_similarity("big pothole", "broken streetlight") == 0.0
    assert text_similarity("", "anything") == 0.0
    assert 0 < text_similarity("pothole near school", "pothole near market") < 1


def test_haversine_known_distance():
    # One degree of latitude is about 111.2 km.
    assert haversine_m(11.0, 77.0, 12.0, 77.0) == pytest.approx(111_195, rel=0.01)
    assert haversine_m(11.5, 77.2, 11.5, 77.2) == 0.0


def test_genuine_duplicate_scores_likely_with_reasons():
    result = score_pair(
        distance_m=12,
        same_category=True,
        hours_apart=3,
        similarity=0.8,
        shared_image=True,
    )
    assert result.band == "likely"
    assert result.score >= 0.75
    assert "Same category" in result.reasons
    assert "Shares an identical photo" in result.reasons


def test_nearby_unrelated_report_scores_unlikely():
    result = score_pair(
        distance_m=420,
        same_category=False,
        hours_apart=24 * 20,
        similarity=0.05,
    )
    assert result.band == "unlikely"
    assert result.score < 0.55


def test_same_spot_same_category_is_at_least_possible():
    result = score_pair(
        distance_m=30, same_category=True, hours_apart=48, similarity=0.1
    )
    assert result.band in {"possible", "likely"}


@pytest.mark.django_db
def test_staff_endpoint_returns_scoped_candidates(client):
    from django.contrib.gis.geos import Point

    from accounts.models import User
    from departments.models import Category
    from issues.models import Issue

    category = Category.objects.create(
        slug="road_damage", name_en="Road damage", name_ta="சாலை சேதம்"
    )
    citizen = User.objects.create_user("resident@example.test")
    admin = User.objects.create_user(
        "admin@example.test", role=User.Role.ADMIN
    )
    base = {
        "category": category,
        "reported_by": citizen,
        "location": Point(77.2383, 11.5052, srid=4326),
        "title": "Pothole at the crossing",
        "description": "Deep pothole in the left lane near the bus stop",
        "request_hash": "a" * 64,
    }
    original = Issue.objects.create(**base, submission_key=uuid.uuid4())
    Issue.objects.create(
        **{
            **base,
            "location": Point(77.2384, 11.5053, srid=4326),
            "title": "Pothole near bus stop crossing",
            "request_hash": "b" * 64,
        },
        submission_key=uuid.uuid4(),
    )
    # Far away and unrelated: must not be suggested.
    Issue.objects.create(
        **{
            **base,
            "location": Point(77.30, 11.60, srid=4326),
            "title": "Streetlight not working",
            "description": "Lamp flickers at night",
            "request_hash": "c" * 64,
        },
        submission_key=uuid.uuid4(),
    )

    # Citizens cannot use the staff endpoint.
    client.force_login(citizen)
    denied = client.post(
        "/api/v1/ai/duplicates/",
        {"issue_id": str(original.pk)},
        content_type="application/json",
    )
    assert denied.status_code in {401, 403}

    client.force_login(admin)
    response = client.post(
        "/api/v1/ai/duplicates/",
        {"issue_id": str(original.pk)},
        content_type="application/json",
    )
    assert response.status_code == 200
    candidates = response.json()["candidates"]
    assert len(candidates) == 1
    assert candidates[0]["band"] in {"possible", "likely"}
    assert candidates[0]["distance_m"] < 50
    assert candidates[0]["reasons"]
