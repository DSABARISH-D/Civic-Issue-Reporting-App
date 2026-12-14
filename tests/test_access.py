from secrets import token_urlsafe
from uuid import UUID

import pytest
from django.contrib.auth.models import AnonymousUser
from django.core.management import call_command
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from audit.models import AuditLog
from departments.models import Department
from issues.models import Issue

pytestmark = pytest.mark.django_db


@pytest.fixture
def owner():
    return User.objects.create_superuser("owner@example.test")


@pytest.fixture
def roads():
    return Department.objects.create(name="Roads", code="roads")


def invite(client, email, role, **extra):
    data = {"email": email, "role": role, **extra}
    return client.post(reverse("invite-staff"), data, content_type="application/json")


def accept(client, token, **extra):
    data = {"token": token, "password": token_urlsafe(24), **extra}
    return client.post(reverse("verify-email"), data, content_type="application/json")


@pytest.mark.parametrize("role", [User.Role.ADMIN, User.Role.OFFICER, User.Role.WORKER])
def test_provision_staff_only_after_verification(
    client, mailoutbox, owner, roads, role
):
    client.force_login(owner)
    fields = {} if role == User.Role.ADMIN else {"department_id": str(roads.pk)}
    email = f"{role}@example.test"
    response = invite(client, email, role, **fields)
    assert response.status_code == 202
    assert not User.objects.filter(email=email).exists()
    assert mailoutbox[0].to == [email]
    code = mailoutbox[0].body.splitlines()[-1]
    recipient = Client()
    assert accept(recipient, code, role="super_admin").status_code == 400
    activation = accept(recipient, code)
    assert activation.status_code == 201
    staff = User.objects.get(email=email)
    assert staff.role == role and not staff.is_superuser and not staff.is_staff
    assert staff.department == (roads if fields else None)
    assert invite(client, email, role, **fields).status_code == 400
    entries = AuditLog.objects.filter(actor=owner, target_id=str(staff.pk))
    assert entries.get(action="staff_invited").request_id == UUID(
        response["X-Request-ID"]
    )
    assert entries.get(action="staff_activated").request_id == UUID(
        activation["X-Request-ID"]
    )


def test_staff_role_and_active_team_are_required(client, mailoutbox, owner, roads):
    client.force_login(owner)
    inactive = Department.objects.create(code="old", name="Retired", is_active=False)
    for role, team in [
        ("citizen", None),
        ("super_admin", None),
        ("worker", None),
        ("officer", None),
        ("worker", inactive),
        ("municipal_admin", roads),
    ]:
        extra = {"department_id": str(team.pk)} if team else {}
        assert invite(client, "new@example.test", role, **extra).status_code == 400
    assert not mailoutbox


@pytest.mark.parametrize("deactivate", ["inviter", "department"])
def test_invite_rechecks_authority_when_used(
    client, owner, roads, mailoutbox, deactivate
):
    client.force_login(owner)
    email = "new@example.test"
    invite(client, email, "officer", department_id=str(roads.pk))
    target = owner if deactivate == "inviter" else roads
    target.is_active = False
    target.save()
    code = mailoutbox[0].body.splitlines()[-1]
    assert accept(Client(), code).status_code == 400
    assert not User.objects.filter(email=email).exists()


def test_only_super_admin_can_issue_staff_invitations(client, mailoutbox):
    call_command("seed_demo")
    assert invite(client, "new@example.test", "municipal_admin").status_code == 403
    for user in User.objects.all():
        client.force_login(user)
        assert invite(client, "new@example.test", "municipal_admin").status_code == 403
    assert not mailoutbox


def test_department_list_respects_scope(client, owner):
    call_command("seed_demo")
    Department.objects.create(code="old", name="Retired", is_active=False)
    url = reverse("departments")
    assert client.get(url).status_code == 403
    for user in User.objects.all():
        client.force_login(user)
        result = client.get(url)
        if user.role == User.Role.CITIZEN:
            assert result.status_code == 403
        elif user.role in (User.Role.ADMIN, User.Role.SUPER_ADMIN):
            assert len(result.json()) == 6
            assert all(row["code"] != "old" for row in result.json())
        else:
            assert [row["code"] for row in result.json()] == ["electrical"]


def test_private_report_scope_for_every_role(owner):
    call_command("seed_demo")
    streetlight = Issue.objects.get(category__slug="streetlight")
    other_citizen = User.objects.create_user("another@example.test")
    other_team = User.objects.create_user(
        "road-officer@example.test",
        role=User.Role.OFFICER,
        department=Department.objects.get(code="roads"),
    )
    admin = User.objects.get(role=User.Role.ADMIN)
    officer = User.objects.get(email="officer@example.test")
    worker = User.objects.get(role=User.Role.WORKER)
    assert Issue.objects.visible_to(admin).count() == 3
    assert Issue.objects.visible_to(streetlight.reported_by).count() == 3
    assert Issue.objects.visible_to(officer).get() == streetlight
    assert Issue.objects.visible_to(worker).get() == streetlight
    assert (
        not Issue.objects.filter(department=None)
        .visible_to(admin)
        .filter(pk=streetlight.pk)
        .exists()
    )

    streetlight.is_public = True
    streetlight.save()
    for user in [AnonymousUser(), other_citizen, other_team, owner]:
        assert not Issue.objects.visible_to(user).exists()

    assignment = streetlight.assignments.get()
    assignment.ended_at = timezone.now()
    assignment.save()
    assert not Issue.objects.visible_to(worker).exists()
    assert Issue.objects.visible_to(officer).get() == streetlight
    Department.objects.filter(pk=streetlight.department_id).update(is_active=False)
    assert not Issue.objects.visible_to(officer).exists()
    admin.is_active = False
    assert not Issue.objects.visible_to(admin).exists()
