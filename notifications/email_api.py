"""HTTPS email API backend.

The free Render tier blocks outbound SMTP, so production mail goes to
an email provider's HTTPS API (Resend-style JSON: from/to/subject/text)
instead. Only the standard library is used, and the API key comes from
settings/environment, never from the repository.

Provider responses are never logged or stored: they can echo recipient
addresses. Errors carry the HTTP status only.
"""

import json
import urllib.error
import urllib.request
from urllib.parse import urlparse

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.mail.backends.base import BaseEmailBackend

TIMEOUT_SECONDS = 10


class EmailApiError(RuntimeError):
    """Delivery failed; the message holds a status, never content."""


def build_payload(from_email, recipients, subject, body):
    return {
        "from": from_email,
        "to": list(recipients),
        "subject": subject,
        "text": body,
    }


def check_api_url(url):
    parsed = urlparse(url)
    local = parsed.hostname in ("127.0.0.1", "localhost", "::1")
    if parsed.scheme != "https" and not (local and parsed.scheme == "http"):
        raise ImproperlyConfigured("CIVIC_EMAIL_API_URL must use HTTPS.")
    if not parsed.netloc:
        raise ImproperlyConfigured("CIVIC_EMAIL_API_URL is not a valid URL.")
    return url


class ApiEmailBackend(BaseEmailBackend):
    def __init__(self, fail_silently=False, **kwargs):
        super().__init__(fail_silently=fail_silently, **kwargs)
        self.url = check_api_url(getattr(settings, "CIVIC_EMAIL_API_URL", ""))
        self.api_key = getattr(settings, "CIVIC_EMAIL_API_KEY", "")
        if not self.api_key:
            raise ImproperlyConfigured(
                "Set CIVIC_EMAIL_API_KEY when CIVIC_EMAIL_API_URL is set."
            )

    def send_messages(self, email_messages):
        sent = 0
        for message in email_messages:
            try:
                self._send_one(message)
            except Exception:
                if not self.fail_silently:
                    raise
            else:
                sent += 1
        return sent

    def _send_one(self, message):
        payload = build_payload(
            message.from_email, message.to, message.subject, message.body
        )
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        # The outbox worker sets this so a retry after a crash can be
        # deduplicated by providers that honour idempotency keys.
        idempotency_key = (message.extra_headers or {}).get("X-Civic-Notification")
        if idempotency_key:
            headers["Idempotency-Key"] = str(idempotency_key)
        request = urllib.request.Request(
            self.url,
            data=json.dumps(payload).encode(),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                status = response.status
        except urllib.error.HTTPError as exc:
            raise EmailApiError(f"email API returned HTTP {exc.code}") from None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise EmailApiError(
                f"email API unreachable: {type(exc).__name__}"
            ) from None
        if not 200 <= status < 300:
            raise EmailApiError(f"email API returned HTTP {status}")
