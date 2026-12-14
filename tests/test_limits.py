from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

import pytest
from django.db import connections
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import Throttled

from accounts.limits import count_request
from accounts.models import RequestLimit

pytestmark = pytest.mark.django_db


def test_limit_by_email_across_ips_and_reset_after_expiry(client, mailoutbox):
    url = reverse("password-reset")
    email = "sample@example.test"
    for i in range(3):
        result = client.post(
            url,
            {"email": email},
            content_type="application/json",
            REMOTE_ADDR=f"192.0.2.{i + 1}",
        )
        assert result.status_code == 202
    result = client.post(
        url, {"email": f" {email.upper()} "}, content_type="application/json"
    )
    assert result.status_code == 429 and int(result["Retry-After"]) > 0
    assert result.json()["code"] == "throttled"
    assert not mailoutbox
    for row in RequestLimit.objects.all():
        assert email not in row.key and "192.0.2." not in row.key
    RequestLimit.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
    assert (
        client.post(url, {"email": email}, content_type="application/json").status_code
        == 202
    )


def test_address_limit_applies_before_validation_and_ignores_forwarded_headers(client):
    for index in range(11):
        response = client.post(
            reverse("register"),
            {},
            content_type="application/json",
            HTTP_X_FORWARDED_FOR=f"192.0.2.{index + 1}",
        )
        assert response.status_code == (429 if index == 10 else 400)
    assert (
        client.post(reverse("login"), {}, content_type="application/json").status_code
        == 400
    )


@pytest.mark.django_db(transaction=True)
def test_concurrent_requests_cannot_both_take_the_last_slot():
    start = Barrier(2)

    def submit():
        try:
            start.wait(timeout=10)
            count_request("test-key", 1, timezone.now())
            return True
        except Throttled:
            return False
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        tasks = [pool.submit(submit) for _ in range(2)]
        assert sum(task.result(timeout=20) for task in tasks) == 1
    assert RequestLimit.objects.get().count == 1
