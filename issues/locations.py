from django.contrib.gis.db.models import PointField
from django.contrib.gis.db.models.functions import Distance, SnapToGrid
from django.contrib.gis.measure import D
from django.db.models import Count, Q
from django.db.models.functions import Cast

from departments.models import Landmark, Ward

from .models import Issue


def ward_for_point(point):
    matches = list(Ward.objects.filter(boundary__covers=point)[:2])
    # A shared edge or overlapping boundaries need municipal review.
    return matches[0] if len(matches) == 1 else None


def search_landmarks(address):
    return Landmark.objects.filter(
        Q(name__icontains=address) | Q(address__icontains=address)
    ).order_by("name")[:6]


def nearest_landmark(point):
    return (
        Landmark.objects.filter(location__dwithin=(point, D(m=200)))
        .annotate(distance=Distance("location", point))
        .order_by("distance", "name")
        .first()
    )


def public_groups(point, radius_m, *, category=None, status=None):
    # The index narrows the scan. Snapping by 0.002 degrees moves a point
    # less than 160 m, so a 200 m margin retains every possible match.
    reports = Issue.objects.filter(is_public=True).nearby(point, radius_m + 200)
    if category:
        reports = reports.filter(category__slug=category)
    if status:
        reports = reports.filter(status=status)

    # Only the displayed point can affect membership in a public search.
    geometry = Cast("location", PointField(srid=4326))
    geography = PointField(srid=4326, geography=True)
    return (
        reports.annotate(area=SnapToGrid(geometry, 0.002))
        .alias(public_point=Cast("area", geography))
        .filter(public_point__dwithin=(point, D(m=radius_m)))
        .values("area", "category__slug", "status")
        .annotate(count=Count("pk"))
        .order_by("area", "category__slug", "status")
    )
