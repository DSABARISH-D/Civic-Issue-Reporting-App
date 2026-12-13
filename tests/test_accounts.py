from uuid import UUID

import pytest
from django.contrib.auth import authenticate, get_user_model
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor

from accounts.models import User

pytestmark = pytest.mark.django_db


def test_first_migration_uses_custom_user():
    assert get_user_model() is User
    tables = connection.introspection.table_names()
    assert "accounts_user" in tables
    assert "auth_user" not in tables


@pytest.mark.django_db(transaction=True)
def test_department_upgrade_preserves_existing_accounts():
    executor = MigrationExecutor(connection)
    latest = executor.loader.graph.leaf_nodes()
    try:
        state = executor.migrate([("accounts", "0001_initial")])
        OldUser = state.apps.get_model("accounts", "User")
        users = [
            OldUser.objects.create(
                email=f"{role}@example.test", role=role, password="!"
            )
            for role in ("citizen", "officer", "worker")
        ]
    finally:
        MigrationExecutor(connection).migrate(latest)

    for old in users:
        user = User.objects.get(pk=old.pk)
        assert (user.email, user.role) == (old.email, old.role)
        if user.role == User.Role.CITIZEN:
            assert user.department_id is None
        else:
            assert not user.department.is_active


def test_email_login_and_citizen_defaults():
    password = "only for the test database"
    user = User.objects.create_user(" Resident@Example.Test ", password)
    user.refresh_from_db()
    assert isinstance(user.pk, UUID)
    assert user.email == "resident@example.test"
    assert user.password != password
    assert user.language == "en"
    assert user.role == User.Role.CITIZEN
    assert user.is_active and not user.is_staff and not user.is_superuser
    assert authenticate(email="RESIDENT@example.test", password=password) == user


def test_email_cannot_be_blank():
    with pytest.raises(ValueError, match="email"):
        User.objects.create_user("   ")


def test_email_stays_unique_after_edits_and_bulk_updates():
    User.objects.create_user("resident@example.test")
    second = User.objects.create_user("second@example.test", language="ta")
    second.email = "RESIDENT@EXAMPLE.TEST"
    with pytest.raises(IntegrityError), transaction.atomic():
        second.save()
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.filter(pk=second.pk).update(email="UPPERCASE@example.test")


def test_superuser_defaults():
    user = User.objects.create_superuser("admin@example.test")
    assert user.is_staff and user.is_superuser
    assert user.role == User.Role.SUPER_ADMIN
    assert not user.has_usable_password()


@pytest.mark.parametrize(
    "options",
    [{"is_staff": False}, {"is_superuser": False}, {"role": User.Role.CITIZEN}],
)
def test_superuser_rejects_conflicting_flags(options):
    with pytest.raises(ValueError, match="Superusers"):
        User.objects.create_superuser("admin@example.test", **options)
