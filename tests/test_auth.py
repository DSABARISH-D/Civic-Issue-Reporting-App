from concurrent.futures import ThreadPoolExecutor
from secrets import token_urlsafe
from threading import Barrier
from uuid import UUID

import pytest
from django.db import connections
from django.test import Client
from django.urls import reverse

from accounts.models import User
from audit.models import AuditLog

pytestmark = pytest.mark.django_db
EMAIL = "resident@example.test"


@pytest.fixture
def browser():
    return Client(enforce_csrf_checks=True)


def csrf(browser):
    response = browser.get(reverse("csrf"))
    assert "no-store" in response["Cache-Control"]
    return response.json()["csrfToken"]


def post(browser, name, data):
    return browser.post(
        reverse(name),
        data,
        content_type="application/json",
        HTTP_X_CSRFTOKEN=csrf(browser),
    )


def test_browser_registration_login_profile_and_logout(browser, mailoutbox, caplog):
    password = token_urlsafe(24)
    response = post(browser, "register", {"email": f"  {EMAIL.upper()}  "})
    assert response.status_code == 202 and not response.content
    assert len(mailoutbox) == 1 and mailoutbox[0].to == [EMAIL]
    assert not User.objects.exists()
    credentials = {"email": EMAIL.upper(), "password": password}
    assert post(browser, "login", credentials).status_code == 403
    code = mailoutbox[0].body.splitlines()[-1]
    data = {"token": code, "password": password, "first_name": "Demo", "language": "ta"}
    assert post(browser, "verify-email", data).status_code == 201
    assert post(browser, "verify-email", data).status_code == 400
    assert post(browser, "register", {"email": EMAIL}).status_code == 202
    assert len(mailoutbox) == 1
    user = User.objects.get()
    assert user.role == User.Role.CITIZEN and user.email == EMAIL
    assert user.check_password(password)
    assert not user.is_superuser and not user.is_staff
    assert browser.get(reverse("profile")).status_code == 403

    old_csrf = csrf(browser)
    login = post(browser, "login", credentials)
    assert login.status_code == 200 and "no-store" in login["Cache-Control"]
    assert login.cookies["sessionid"]["httponly"]
    assert login.json() == {
        "id": str(user.pk),
        "email": EMAIL,
        "role": "citizen",
        "department_id": None,
        "language": "ta",
        "first_name": "Demo",
        "last_name": "",
    }
    url = reverse("profile")
    assert browser.get(url).json() == login.json()
    changes = {"first_name": "Sample", "last_name": "Resident", "language": "en"}
    assert (
        browser.patch(
            url, changes, content_type="application/json", HTTP_X_CSRFTOKEN=old_csrf
        ).status_code
        == 403
    )
    edited = browser.patch(
        url, changes, content_type="application/json", HTTP_X_CSRFTOKEN=csrf(browser)
    )
    assert edited.json() == login.json() | changes
    user.refresh_from_db()
    assert user.language == "en" and user.first_name == "Sample"

    assert browser.post(reverse("logout")).status_code == 403
    assert post(browser, "logout", {}).status_code == 204
    assert browser.get(url).status_code == 403
    for private_value in [code, password, EMAIL, old_csrf]:
        assert private_value not in caplog.text


@pytest.mark.parametrize(
    "name",
    [
        "register",
        "verify-email",
        "login",
        "password-reset",
        "confirm-reset",
        "invite-staff",
    ],
)
def test_writes_require_csrf_even_before_login(browser, name, mailoutbox):
    response = browser.post(reverse(name), {}, content_type="application/json")
    assert response.status_code == 403
    assert response.json()["code"] == "csrf_failed"
    assert not mailoutbox


def test_only_a_session_can_open_a_profile(browser):
    response = browser.get(reverse("profile"), HTTP_AUTHORIZATION="Bearer example")
    assert response.status_code == 403
    assert response.json()["code"] == "not_authenticated"


def test_bad_weak_or_expired_signup_cannot_create_an_account(
    browser, mailoutbox, settings
):
    assert post(browser, "register", {"email": "bad"}).status_code == 400
    assert (
        post(browser, "register", {"email": EMAIL, "role": "officer"}).status_code
        == 400
    )
    assert not mailoutbox
    post(browser, "register", {"email": EMAIL})
    token = mailoutbox[0].body.splitlines()[-1]
    data = {"token": token, "password": token_urlsafe(24)}
    for invalid in [
        {"token": token + "x"},
        {"password": "123"},
        {"password": " " * 20},
        {"language": "unknown"},
        {"role": "super_admin"},
        {"is_staff": True},
    ]:
        result = post(browser, "verify-email", data | invalid)
        assert result.status_code == 400
        assert result.json()["fields"]
    settings.SIGNUP_TIMEOUT = -1
    assert post(browser, "verify-email", data).status_code == 400
    assert not User.objects.exists()


def test_profile_disallows_changes_to_identity_and_access(browser):
    user = User.objects.create_user(EMAIL)
    browser.force_login(user)
    for change in [
        {"role": "municipal_admin"},
        {"is_staff": True},
        {"is_superuser": True},
        {"email": "other@example.test"},
        {"password": token_urlsafe(20)},
        {"is_active": False},
        {"department_id": None},
        {"language": "unknown"},
    ]:
        response = browser.patch(
            reverse("profile"),
            {"first_name": "Edit"} | change,
            content_type="application/json",
            HTTP_X_CSRFTOKEN=csrf(browser),
        )
        assert response.status_code == 400
        assert change.keys() <= response.json()["fields"].keys()
    user.refresh_from_db()
    assert user.first_name == "" and user.role == User.Role.CITIZEN


def test_reset_is_single_use_and_ends_old_sessions(browser, mailoutbox):
    user = User.objects.create_user(EMAIL, token_urlsafe(24))
    previous = Client()
    previous.force_login(user)
    unknown = post(browser, "password-reset", {"email": "absent@example.test"})
    assert not mailoutbox
    known = post(browser, "password-reset", {"email": EMAIL.upper()})
    assert known.status_code == unknown.status_code == 202
    assert known.content == unknown.content == b""
    token = mailoutbox[0].body.splitlines()[-1]
    data = {"token": token, "password": token_urlsafe(24)}
    assert post(browser, "verify-email", data).status_code == 400
    assert post(browser, "confirm-reset", data | {"password": "123"}).status_code == 400
    assert (
        post(browser, "confirm-reset", data | {"token": token + "x"}).status_code == 400
    )
    response = post(browser, "confirm-reset", data)
    assert response.status_code == 204
    assert post(browser, "confirm-reset", data).status_code == 400
    assert previous.get(reverse("profile")).status_code == 403
    assert browser.get(reverse("profile")).status_code == 403
    assert (
        post(
            browser, "login", {"email": EMAIL, "password": data["password"]}
        ).status_code
        == 200
    )
    entry = AuditLog.objects.get(action="password_reset")
    assert entry.request_id == UUID(response["X-Request-ID"]) and entry.actor == user


def test_expired_reset_and_signup_codes_cannot_reset_password(
    browser, mailoutbox, settings
):
    post(browser, "register", {"email": EMAIL})
    signup = mailoutbox[0].body.splitlines()[-1]
    old = token_urlsafe(24)
    user = User.objects.create_user(EMAIL, old)
    post(browser, "password-reset", {"email": EMAIL})
    reset = mailoutbox[-1].body.splitlines()[-1]
    password = token_urlsafe(24)
    assert (
        post(
            browser, "confirm-reset", {"token": signup, "password": password}
        ).status_code
        == 400
    )
    settings.PASSWORD_RESET_TIMEOUT = -1
    assert (
        post(
            browser, "confirm-reset", {"token": reset, "password": password}
        ).status_code
        == 400
    )
    user.refresh_from_db()
    assert user.check_password(old)


def test_disabled_and_demo_accounts_cannot_be_claimed(browser, mailoutbox):
    password = token_urlsafe(24)
    disabled = User.objects.create_user(EMAIL, password, is_active=False)
    demo = User.objects.create_user("demo@example.test")
    for user in [disabled, demo]:
        data = {"email": user.email}
        assert post(browser, "register", data).status_code == 202
        assert post(browser, "password-reset", data).status_code == 202
        assert post(browser, "login", data | {"password": password}).status_code == 403
    assert not mailoutbox


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(
    "start, confirm, success",
    [("register", "verify-email", 201), ("password-reset", "confirm-reset", 204)],
)
def test_concurrent_code_use_has_one_winner(
    browser, mailoutbox, start, confirm, success
):
    if start == "password-reset":
        User.objects.create_user(EMAIL, token_urlsafe(24))
    post(browser, start, {"email": EMAIL})
    token = mailoutbox[0].body.splitlines()[-1]
    ready = Barrier(2)

    def submit():
        try:
            password = token_urlsafe(24)
            ready.wait(timeout=10)
            response = post(
                Client(enforce_csrf_checks=True),
                confirm,
                {"token": token, "password": password},
            )
            return response.status_code, password
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        tasks = [pool.submit(submit) for _ in range(2)]
        outcomes = [task.result(timeout=20) for task in tasks]
    assert sorted(status for status, _ in outcomes) == [success, 400]
    user = User.objects.get(email=EMAIL)
    assert user.check_password(dict(outcomes)[success])
