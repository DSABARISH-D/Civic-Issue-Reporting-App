"""Urgency scoring (pure), the staff endpoint and the override audit (DB)."""

import uuid

import pytest

from issues.urgency import MAX_POINTS, score_urgency


def test_factor_points_sum_to_one_hundred():
    assert sum(MAX_POINTS.values()) == 100
    result = score_urgency(
        category_slug="electrical_hazard",
        vote_count=50,
        duplicate_count=9,
        age_days=90,
        overdue_days=30,
    )
    assert result.score == 100
    assert result.suggested_priority == "critical"
    assert {f["factor"] for f in result.factors} == set(MAX_POINTS)


def test_serious_hazard_with_no_votes_scores_high():
    result = score_urgency(category_slug="electrical_hazard", vote_count=0)
    assert result.suggested_priority == "high"
    assert result.score >= 40
    assert "High-risk category" in result.reasons


def test_low_risk_fresh_report_scores_low():
    result = score_urgency(category_slug="other", vote_count=0)
    assert result.suggested_priority == "low"


def test_unknown_category_never_jumps_the_queue():
    result = score_urgency(category_slug="brand_new_category")
    assert result.suggested_priority == "low"


def test_votes_corroborate_but_cannot_dominate():
    many_votes = score_urgency(category_slug="garbage", vote_count=100)
    hazard = score_urgency(category_slug="electrical_hazard", vote_count=0)
    assert many_votes.score < hazard.score + 15
    # Vote points are capped however many residents vote.
    vote_factor = next(f for f in many_votes.factors if f["factor"] == "votes")
    assert vote_factor["points"] == MAX_POINTS["votes"]


def test_overdue_and_age_raise_the_suggestion():
    fresh = score_urgency(category_slug="road_damage")
    stale = score_urgency(
        category_slug="road_damage", age_days=14, overdue_days=7
    )
    assert fresh.suggested_priority == "medium"
    assert stale.suggested_priority == "high"
    assert any("Overdue" in reason for reason in stale.reasons)


def test_deadline_within_a_day_adds_a_little():
    soon = score_urgency(category_slug="traffic", due_in_hours=12)
    later = score_urgency(category_slug="traffic", due_in_hours=72)
    assert soon.score == later.score + 5


def test_linked_duplicates_add_corroboration():
    alone = score_urgency(category_slug="streetlight")
    corroborated = score_urgency(category_slug="streetlight", duplicate_count=2)
    assert corroborated.score == alone.score + 10
    assert any("duplicate" in reason for reason in corroborated.reasons)


def test_negative_inputs_are_clamped():
    result = score_urgency(
        category_slug="garbage", vote_count=-3, duplicate_count=-1, age_days=-2
    )
    assert result.score >= 0


@pytest.mark.django_db
def test_staff_endpoint_suggests_without_changing_anything(client):
    from django.contrib.gis.geos import Point

    from accounts.models import User
    from audit.models import AuditLog
    from departments.models import Category, Department
    from issues.models import Issue, IssueVote, Status

    hazard = Category.objects.create(
        slug="electrical_hazard", name_en="Electrical hazards", name_ta="ஆபத்து"
    )
    citizen = User.objects.create_user("resident@example.test")
    admin = User.objects.create_user("admin@example.test", role=User.Role.ADMIN)
    team = Department.objects.create(code="electrical", name="Electrical")
    officer = User.objects.create_user(
        "officer@example.test", role=User.Role.OFFICER, department=team
    )
    issue = Issue.objects.create(
        category=hazard,
        reported_by=citizen,
        location=Point(77.2383, 11.5052, srid=4326),
        title="Exposed live wire",
        description="A snapped cable is sparking on the footpath",
        request_hash="a" * 64,
        submission_key=uuid.uuid4(),
    )
    # A linked duplicate corroborates the hazard.
    Issue.objects.create(
        category=hazard,
        reported_by=citizen,
        location=Point(77.2384, 11.5053, srid=4326),
        title="Sparking cable",
        description="Same snapped cable",
        request_hash="b" * 64,
        submission_key=uuid.uuid4(),
        status=Status.DUPLICATE,
        duplicate_of=issue,
    )
    IssueVote.objects.create(issue=issue, citizen=citizen)

    # Citizens cannot use the staff endpoint.
    client.force_login(citizen)
    denied = client.post(
        "/api/v1/ai/urgency/",
        {"issue_id": str(issue.pk)},
        content_type="application/json",
    )
    assert denied.status_code in {401, 403}

    # An officer cannot see an unrouted ticket outside their department.
    client.force_login(officer)
    hidden = client.post(
        "/api/v1/ai/urgency/",
        {"issue_id": str(issue.pk)},
        content_type="application/json",
    )
    assert hidden.status_code == 404

    client.force_login(admin)
    response = client.post(
        "/api/v1/ai/urgency/",
        {"issue_id": str(issue.pk)},
        content_type="application/json",
    )
    assert response.status_code == 200
    data = response.json()
    assert data["suggested_priority"] in {"high", "critical"}
    assert data["current_priority"] == "medium"
    assert data["differs_from_current"] is True
    assert data["inputs"]["duplicate_reports"] == 1
    assert data["inputs"]["votes"] == 1
    assert data["reasons"] and data["factors"]

    # The suggestion alone changed nothing and wrote no audit entry.
    issue.refresh_from_db()
    assert issue.priority == "medium" and issue.version == 1
    assert not AuditLog.objects.filter(issue=issue).exists()

    # Overriding the suggestion keeps an audit trail of both values.
    result = client.post(
        f"/api/v1/issues/{issue.pk}/priority/",
        {
            "version": issue.version,
            "priority": "critical",
            "reason": "Wire is over a school crossing",
        },
        content_type="application/json",
    )
    assert result.status_code == 200
    issue.refresh_from_db()
    assert issue.priority == "critical"
    overridden = AuditLog.objects.get(
        issue=issue, action="priority_suggestion_overridden"
    )
    assert "chosen=critical" in overridden.target_id
    assert "suggested=" in overridden.target_id
    assert overridden.reason == "Wire is over a school crossing"
    assert AuditLog.objects.filter(
        issue=issue, action="priority_changed"
    ).exists()


@pytest.mark.django_db
def test_accepting_the_suggestion_is_audited_too(client):
    from django.contrib.gis.geos import Point

    from accounts.models import User
    from audit.models import AuditLog
    from departments.models import Category
    from issues.models import Issue

    category = Category.objects.create(
        slug="streetlight", name_en="Streetlight failure", name_ta="விளக்கு"
    )
    citizen = User.objects.create_user("resident@example.test")
    admin = User.objects.create_user("admin@example.test", role=User.Role.ADMIN)
    issue = Issue.objects.create(
        category=category,
        reported_by=citizen,
        location=Point(77.2383, 11.5052, srid=4326),
        title="Streetlight out",
        description="Lamp stays dark",
        request_hash="c" * 64,
        submission_key=uuid.uuid4(),
        priority="low",
    )
    client.force_login(admin)
    # Fresh streetlight suggests medium; accepting it is audited as such.
    result = client.post(
        f"/api/v1/issues/{issue.pk}/priority/",
        {"version": 1, "priority": "medium", "reason": "Matches suggestion"},
        content_type="application/json",
    )
    assert result.status_code == 200
    accepted = AuditLog.objects.get(
        issue=issue, action="priority_suggestion_accepted"
    )
    assert "suggested=medium" in accepted.target_id
