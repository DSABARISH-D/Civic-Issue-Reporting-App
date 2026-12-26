from django.contrib.gis.geos import Point
from django.db import InterfaceError, OperationalError
from django.shortcuts import render
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_safe
from rest_framework.parsers import JSONParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.limits import check_limit
from config.errors import NotReady
from departments.models import Category

from .citizen_views import STATUS_TEXT, TEXT, page_language
from .locations import nearest_landmark, public_groups, search_landmarks, ward_for_point
from .models import Status
from .serializers import AddressInput, Coordinates, NearbyInput
from .views import ReportPages


@never_cache
@require_safe
@xframe_options_sameorigin
def map_page(request):
    lang = page_language(request)
    try:
        categories = list(
            Category.objects.order_by("name_en").values("slug", "name_en", "name_ta")
        )
    except (OperationalError, InterfaceError):
        categories = []
    return render(
        request,
        "issues/map.html",
        {
            "categories": categories,
            "statuses": [
                (
                    value,
                    STATUS_TEXT["ta"][value] if lang == "ta" else label,
                )
                for value, label in Status.choices
            ],
            "lang": lang,
            "picker": request.GET.get("picker") == "1",
            "t": TEXT[lang],
        },
    )


@method_decorator([never_cache, csrf_protect], name="dispatch")
class MapView(APIView):
    authentication_classes = ()
    permission_classes = (AllowAny,)
    parser_classes = (JSONParser,)

    def handle_exception(self, exc):
        if isinstance(exc, (OperationalError, InterfaceError)):
            exc = NotReady()
        return super().handle_exception(exc)


class SearchAddress(MapView):
    def post(self, request):
        check_limit(request, 60)
        form = AddressInput(data=request.data)
        form.is_valid(raise_exception=True)
        places = search_landmarks(form.validated_data["address"])
        return Response(
            [
                {
                    "name": place.name,
                    "address": place.address,
                    "latitude": place.location.y,
                    "longitude": place.location.x,
                }
                for place in places
            ]
        )


class LookupPoint(MapView):
    def post(self, request):
        check_limit(request, 60)
        form = Coordinates(data=request.data)
        form.is_valid(raise_exception=True)
        coords = form.validated_data
        point = Point(coords["longitude"], coords["latitude"], srid=4326)
        ward = ward_for_point(point)
        place = nearest_landmark(point)
        return Response(
            {
                "ward": ward.name if ward else None,
                "landmark": place.name if place else None,
                "address": place.address if place else None,
            }
        )


class Nearby(MapView):
    def get(self, request):
        check_limit(request, 120)
        form = NearbyInput(data=request.query_params)
        form.is_valid(raise_exception=True)
        fields = form.validated_data
        groups = public_groups(
            Point(fields["longitude"], fields["latitude"], srid=4326),
            fields["radius_m"],
            category=fields.get("category"),
            status=fields.get("status"),
        )
        pages = ReportPages()
        page = pages.paginate_queryset(groups, request)
        return pages.get_paginated_response(
            [
                {
                    "latitude": round(group["area"].y, 3),
                    "longitude": round(group["area"].x, 3),
                    "category": group["category__slug"],
                    "status": group["status"],
                    "count": group["count"],
                }
                for group in page
            ]
        )
