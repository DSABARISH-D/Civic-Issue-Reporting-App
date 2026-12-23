"""Explainable duplicate-candidate scoring for staff review.

The scoring functions are pure Python so they can be unit-tested without a
database. ``find_duplicate_candidates`` is the only database-aware part and
imports Django lazily. Scores are suggestions for a human reviewer: nothing
here links, merges or closes a report automatically.
"""

import math
import re
from dataclasses import dataclass

MAX_RADIUS_M = 500.0
MAX_AGE_DAYS = 90
POSSIBLE_THRESHOLD = 0.55
LIKELY_THRESHOLD = 0.75

_STOPWORDS = frozenset(
    "the a an and or of at in on near is are was were it this that with for to "
    "from by be has have had not but our my we i".split()
)
_TOKEN = re.compile(r"[a-z0-9]+")


def tokenize(text):
    """Lowercase word tokens, dropping stopwords and very short words."""
    return {
        token
        for token in _TOKEN.findall((text or "").casefold())
        if len(token) >= 3 and token not in _STOPWORDS
    }


def text_similarity(first, second):
    """Jaccard similarity of two report texts, from 0.0 to 1.0."""
    left, right = tokenize(first), tokenize(second)
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


def haversine_m(lat1, lon1, lat2, lon2):
    """Great-circle distance in metres between two WGS84 points."""
    radius = 6_371_008.8
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = (
        math.sin(d_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    )
    return 2 * radius * math.asin(min(1.0, math.sqrt(a)))


@dataclass(frozen=True)
class DuplicateScore:
    score: float
    band: str  # "likely", "possible" or "unlikely"
    reasons: tuple


def score_pair(
    *,
    distance_m,
    same_category,
    hours_apart,
    similarity,
    shared_image=False,
):
    """Score one pair of reports and explain the result in plain words.

    Weights: location 0.35, text 0.25, category 0.20, recency 0.10 and a
    shared photo checksum 0.10. Location and recency decay linearly to zero
    at 500 metres and 30 days.
    """
    distance_m = max(0.0, float(distance_m))
    hours_apart = abs(float(hours_apart))
    similarity = min(1.0, max(0.0, float(similarity)))

    location = max(0.0, 1.0 - distance_m / MAX_RADIUS_M)
    recency = max(0.0, 1.0 - hours_apart / (30 * 24))
    score = (
        0.35 * location
        + 0.25 * similarity
        + 0.20 * (1.0 if same_category else 0.0)
        + 0.10 * recency
        + 0.10 * (1.0 if shared_image else 0.0)
    )
    score = round(min(1.0, score), 4)

    reasons = []
    if distance_m <= 50:
        reasons.append(f"Only {distance_m:.0f} m apart")
    elif distance_m <= MAX_RADIUS_M:
        reasons.append(f"{distance_m:.0f} m apart")
    if same_category:
        reasons.append("Same category")
    if similarity >= 0.5:
        reasons.append("Very similar description")
    elif similarity >= 0.25:
        reasons.append("Similar description")
    if hours_apart <= 24:
        reasons.append("Reported within a day of each other")
    if shared_image:
        reasons.append("Shares an identical photo")

    if score >= LIKELY_THRESHOLD:
        band = "likely"
    elif score >= POSSIBLE_THRESHOLD:
        band = "possible"
    else:
        band = "unlikely"
    return DuplicateScore(score=score, band=band, reasons=tuple(reasons))


def find_duplicate_candidates(issue, user, *, limit=5):
    """Return scored open reports near ``issue`` within the user's scope.

    Visibility follows ``Issue.objects.visible_to`` so staff only ever see
    candidates they could already open. Closed, rejected, resolved and
    already-linked duplicate reports are excluded.
    """
    from datetime import timedelta

    from django.contrib.gis.db.models.functions import Distance

    from .models import OPEN_STATUSES, Issue

    limit = max(1, min(int(limit), 20))
    since = issue.created_at - timedelta(days=MAX_AGE_DAYS)
    until = issue.created_at + timedelta(days=MAX_AGE_DAYS)
    candidates = (
        Issue.objects.visible_to(user)
        .filter(status__in=OPEN_STATUSES, created_at__range=(since, until))
        .exclude(pk=issue.pk)
        .nearby(issue.location, MAX_RADIUS_M)
        .annotate(distance=Distance("location", issue.location))
        .select_related("category")
        .prefetch_related("images")
        .order_by("distance")[:50]
    )

    own_checksums = {image.checksum for image in issue.images.all()}
    own_text = f"{issue.title} {issue.description}"
    results = []
    for candidate in candidates:
        distance_m = candidate.distance.m if candidate.distance else MAX_RADIUS_M
        shared = bool(
            own_checksums
            & {image.checksum for image in candidate.images.all()}
        )
        scored = score_pair(
            distance_m=distance_m,
            same_category=candidate.category_id == issue.category_id,
            hours_apart=abs(
                (candidate.created_at - issue.created_at).total_seconds()
            )
            / 3600,
            similarity=text_similarity(
                own_text, f"{candidate.title} {candidate.description}"
            ),
            shared_image=shared,
        )
        if scored.band == "unlikely":
            continue
        results.append(
            {
                "id": str(candidate.pk),
                "ticket_number": candidate.ticket_number,
                "status": candidate.status,
                "category": candidate.category.slug,
                "distance_m": round(distance_m),
                "score": scored.score,
                "band": scored.band,
                "reasons": list(scored.reasons),
                "created_at": candidate.created_at.isoformat(),
            }
        )
    results.sort(key=lambda item: (-item["score"], item["distance_m"]))
    return results[:limit]
