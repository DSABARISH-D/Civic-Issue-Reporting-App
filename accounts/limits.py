from datetime import timedelta
from math import ceil

from django.db import transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac
from rest_framework.exceptions import Throttled

from .models import RequestLimit


@transaction.atomic
def count_request(key, maximum, now):
    limit, _ = RequestLimit.objects.select_for_update().get_or_create(
        key=key, defaults={"expires_at": now + timedelta(minutes=10)}
    )
    if limit.count >= maximum:
        raise Throttled(wait=ceil((limit.expires_at - now).total_seconds()))
    limit.count += 1
    limit.save(update_fields=["count"])


def check_limit(request, maximum, *, email=None):
    """Share limits across workers without storing email addresses or IPs."""
    now = timezone.now()
    if email is None:
        RequestLimit.objects.filter(expires_at__lte=now).delete()
        identity = "ip:" + request.META.get("REMOTE_ADDR", "unknown")
    else:
        identity = "email:" + email
    key = salted_hmac(
        "accounts." + request.resolver_match.url_name, identity, algorithm="sha256"
    ).hexdigest()
    count_request(key, maximum, now)
