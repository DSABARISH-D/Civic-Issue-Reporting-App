import json
from contextlib import ExitStack
from hashlib import sha256

from django.contrib.gis.geos import Point
from django.db import transaction
from rest_framework.exceptions import APIException

from ai_engine.choices import record_choice
from notifications.models import Channel, Notification

from .locations import ward_for_point
from .models import Issue, StatusHistory
from .photos import save_photo


class SubmissionConflict(APIException):
    status_code = 409
    default_code = "submission_conflict"
    default_detail = "This key was used for a different report. Start a new draft."


def submit_report(
    *,
    reporter,
    key,
    category,
    latitude,
    longitude,
    title,
    description,
    address="",
    accuracy_m=None,
    images=(),
    category_hint="",
):
    fields = {
        "title": title,
        "description": description,
        "address": address,
        "accuracy_m": accuracy_m,
    }
    content = {
        **fields,
        "category": category.slug,
        "latitude": latitude,
        "longitude": longitude,
        "images": [image.original_checksum for image in images],
    }
    digest = sha256(
        json.dumps(content, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()

    point = Point(longitude, latitude, srid=4326)
    # Keep the files only if the outermost database transaction commits.
    with ExitStack() as cleanup:
        with transaction.atomic(durable=True):
            issue, created = Issue.objects.get_or_create(
                reported_by=reporter,
                submission_key=key,
                defaults={
                    **fields,
                    "category": category,
                    "location": point,
                    "ward": lambda: ward_for_point(point),
                    "request_hash": digest,
                },
            )
            if not created:
                if issue.request_hash != digest:
                    raise SubmissionConflict()
                return issue, False

            for position, photo in enumerate(images, start=1):
                save_photo(issue, photo, position, cleanup)
            if images and category_hint:
                record_choice(issue, images[0], category_hint)
            event = StatusHistory.objects.create(
                issue=issue,
                version=issue.version,
                status=issue.status,
                actor=reporter,
                created_at=issue.created_at,
            )
            Notification.objects.create(
                recipient=reporter, event=event, channel=Channel.IN_APP
            )
        cleanup.pop_all()
    return issue, True
