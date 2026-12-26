from datetime import timedelta
from ipaddress import ip_address
from math import ceil

from django.conf import settings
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


def client_ip(request):
    """Real client IP, trusting X-Forwarded-For only behind our proxy.

    On Render every request arrives from the proxy, so REMOTE_ADDR alone
    would put all residents in one shared rate-limit bucket. The header is
    honoured only when CIVIC_TRUST_PROXY=1 (the proxy sets it itself);
    otherwise a client could spoof it to dodge limits.
    """
    if getattr(settings, "CIVIC_TRUST_PROXY", False):
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
        first = forwarded.split(",")[0].strip()
        try:
            return str(ip_address(first))
        except ValueError:
            pass
    return request.META.get("REMOTE_ADDR", "unknown")


def check_limit(request, maximum, *, email=None, identity=None):
    """Share limits across workers without storing emails, IPs or user ids."""
    now = timezone.now()
    if identity is None and email is None:
        RequestLimit.objects.filter(expires_at__lte=now).delete()
        identity = "ip:" + client_ip(request)
    elif identity is None:
        identity = "email:" + email
    key = salted_hmac(
        "accounts." + request.resolver_match.url_name, identity, algorithm="sha256"
    ).hexdigest()
    count_request(key, maximum, now)
