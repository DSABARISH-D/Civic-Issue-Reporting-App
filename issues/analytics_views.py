"""Analytics API: JSON summary and CSV export, same scope rules for both."""

import csv
import io

from django.http import HttpResponse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from rest_framework import serializers
from rest_framework.permissions import BasePermission
from rest_framework.response import Response

from accounts.limits import check_limit
from config.serializers import InputSerializer

from .analytics import MAX_RANGE_DAYS, build_summary, can_view_analytics
from .analytics_core import CSV_COLUMNS, summary_csv_rows
from .views import PrivateView


class AnalyticsAccess(BasePermission):
    def has_permission(self, request, view):
        return can_view_analytics(request.user)


class AnalyticsFilters(InputSerializer):
    department = serializers.SlugField(max_length=50, required=False)
    ward = serializers.SlugField(max_length=50, required=False)
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)

    def validate(self, attrs):
        start, end = attrs.get("date_from"), attrs.get("date_to")
        if start and end:
            if end < start:
                raise serializers.ValidationError(
                    {"date_to": "End date must not be before the start date."}
                )
            if (end - start).days >= MAX_RANGE_DAYS:
                raise serializers.ValidationError(
                    {"date_to": f"Choose a range of at most {MAX_RANGE_DAYS} days."}
                )
        return attrs


def _summary(request):
    form = AnalyticsFilters(data=request.query_params.dict())
    form.is_valid(raise_exception=True)
    return build_summary(request.user, **form.validated_data)


@method_decorator(never_cache, name="dispatch")
class AnalyticsSummary(PrivateView):
    """Ward/department totals. Officers only ever see their own department."""

    permission_classes = (AnalyticsAccess,)

    def get(self, request):
        check_limit(request, 60)
        return Response(_summary(request))


@method_decorator(never_cache, name="dispatch")
class AnalyticsExport(PrivateView):
    """The same scoped summary as a CSV download; no report-level rows."""

    permission_classes = (AnalyticsAccess,)

    def get(self, request):
        check_limit(request, 30)
        summary = _summary(request)
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(summary_csv_rows(summary))
        today = timezone.localdate().isoformat()
        response = HttpResponse(
            "\ufeff" + buffer.getvalue(), content_type="text/csv; charset=utf-8"
        )
        response["Content-Disposition"] = (
            f'attachment; filename="civicconnect-analytics-{today}.csv"'
        )
        response["X-Content-Type-Options"] = "nosniff"
        return response
