"""Pure notification policy: message text, retry timing, escalation.

No Django imports here, so these rules stay unit-testable without a
database or GIS libraries.
"""

from datetime import timedelta

STATUS_LABELS = {
    "submitted": "received",
    "under_review": "under review",
    "verified": "verified",
    "assigned": "assigned to a repair team",
    "in_progress": "being repaired",
    "resolved": "marked repaired",
    "closed": "closed",
    "rejected": "not accepted",
    "duplicate": "linked to an earlier report",
}

MAX_RETRY_DELAY_SECONDS = 3600

# Hours past the deadline at which each escalation level starts.
ESCALATION_HOURS = {1: 0, 2: 24, 3: 72}


def status_email(ticket_number, status, public_note="", site_url=""):
    """Subject and body for a report-status email.

    Deliberately minimal: ticket number and status only. Report text,
    address and photos never leave the authenticated site by email.
    """
    label = STATUS_LABELS.get(status, status.replace("_", " "))
    subject = f"CivicConnect {ticket_number}: report {label}"
    lines = [
        f"Your report {ticket_number} is now {label}.",
    ]
    note = (public_note or "").strip()
    if note:
        lines += ["", f"Update from the municipal team: {note}"]
    if site_url:
        lines += ["", f"Track your report: {site_url.rstrip('/')}/reports/"]
    lines += ["", "You are receiving this because you filed this report."]
    return subject, "\n".join(lines)


def retry_delay(attempts, base_seconds=60):
    """Exponential backoff after `attempts` failed deliveries (1-based)."""
    if attempts < 1:
        attempts = 1
    seconds = min(base_seconds * 2 ** (attempts - 1), MAX_RETRY_DELAY_SECONDS)
    return timedelta(seconds=seconds)


def escalation_level(due_at, now):
    """Highest overdue escalation level reached, or 0 if not overdue."""
    if due_at is None or now <= due_at:
        return 0
    overdue = now - due_at
    level = 0
    for candidate, hours in sorted(ESCALATION_HOURS.items()):
        if overdue >= timedelta(hours=hours):
            level = candidate
    return level
