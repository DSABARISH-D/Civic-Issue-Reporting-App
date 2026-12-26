"""Cached public reference data (categories).

Categories change rarely and contain no account or report data, so they
are safe to cache briefly. Nothing private is ever cached here: no
tickets, no users, no notifications.
"""

from django.core.cache import cache

from departments.models import Category

CATEGORY_TTL_SECONDS = 300


def category_rows():
    """Category slug/name rows for public pages, cached for 5 minutes."""
    rows = cache.get("reference:categories")
    if rows is None:
        rows = list(
            Category.objects.order_by("name_en").values("slug", "name_en", "name_ta")
        )
        cache.set("reference:categories", rows, CATEGORY_TTL_SECONDS)
    return rows


def category_objects():
    """Category objects for the report form, cached for 5 minutes."""
    rows = cache.get("reference:category-objects")
    if rows is None:
        rows = list(Category.objects.order_by("name_en"))
        cache.set("reference:category-objects", rows, CATEGORY_TTL_SECONDS)
    return rows
