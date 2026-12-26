from uuid import UUID

from django.core.exceptions import (
    RequestDataTooBig,
    TooManyFieldsSent,
    TooManyFilesSent,
)
from django.core.files.storage import default_storage
from django.db import InterfaceError, OperationalError
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from rest_framework.exceptions import ParseError, ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.limits import check_limit
from accounts.models import User
from config.errors import NotReady
from departments.models import Category

from .models import Issue, ResolutionEvidence
from .photos import PhotoUnavailable, UploadTooLarge
from .queue import QueueAccess, QueueItem, filtered_queue
from .serializers import HistoryEntry, ReportDetail, ReportInput, ReportSummary, receipt
from .submission import submit_report


class ReportPages(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100


class Categories(APIView):
    authentication_classes = ()
    permission_classes = (AllowAny,)

    def get(self, request):
        categories = Category.objects.order_by("slug").values(
            "slug", "name_en", "name_ta"
        )
        pages = ReportPages()
        page = pages.paginate_queryset(categories, request)
        return pages.get_paginated_response(page)


class IsCitizen(BasePermission):
    def has_permission(self, request, view):
        user = request.user
        return (
            user.is_authenticated and user.is_active and user.role == User.Role.CITIZEN
        )


@method_decorator(never_cache, name="dispatch")
class PrivateView(APIView):
    permission_classes = (IsCitizen,)

    def reports(self):
        return Issue.objects.visible_to(self.request.user).select_related(
            "category", "ward"
        )

    def get_report(self, pk):
        return get_object_or_404(self.reports(), pk=pk)


class UploadLimits:
    def initial(self, request, *args, **kwargs):
        # Check the body size before session authentication parses multipart data.
        try:
            length = int(request.META.get("CONTENT_LENGTH") or 0)
        except ValueError as exc:
            raise ParseError("Invalid content length.") from exc
        if length > 16 * 1024 * 1024:
            raise UploadTooLarge()
        super().initial(request, *args, **kwargs)

    def handle_exception(self, exc):
        if isinstance(exc, (OperationalError, InterfaceError)):
            exc = NotReady()
        elif isinstance(exc, (RequestDataTooBig, TooManyFieldsSent, TooManyFilesSent)):
            exc = UploadTooLarge()
        return super().handle_exception(exc)


class ReportCollection(UploadLimits, PrivateView):
    parser_classes = (JSONParser, MultiPartParser)

    def get_permissions(self):
        if self.request.method in ("GET", "HEAD"):
            return [QueueAccess()]
        return super().get_permissions()

    def get(self, request):
        reports, _ = filtered_queue(request.user, request.query_params.dict())
        pages = ReportPages()
        page = pages.paginate_queryset(reports, request)
        items = QueueItem(page, many=True, context={"user": request.user})
        return pages.get_paginated_response(items.data)

    def post(self, request):
        # Spam guard: 10 reports per account and 30 per IP per 10 minutes.
        # Idempotent retries of the same draft count too, but the offline
        # queue retries rarely, so honest residents stay well under this.
        check_limit(request, 10, identity=f"user:{request.user.pk}")
        check_limit(request, 30)
        try:
            key = UUID(request.headers.get("Idempotency-Key", ""))
        except ValueError as exc:
            raise ValidationError(
                {"Idempotency-Key": "Supply a UUID for this draft."}
            ) from exc

        form = ReportInput(data=request.data)
        form.is_valid(raise_exception=True)
        issue, created = submit_report(
            reporter=request.user, key=key, **form.validated_data
        )
        return Response(
            receipt(issue),
            status=201 if created else 200,
            headers={"Location": reverse("report-detail", args=[issue.pk])},
        )


class MyReports(PrivateView):
    def get(self, request):
        reports = self.reports()
        if "ticket_number" in request.query_params:
            reports = reports.filter(
                ticket_number=request.query_params["ticket_number"]
            )
        pages = ReportPages()
        page = pages.paginate_queryset(reports.order_by("-created_at", "-id"), request)
        return pages.get_paginated_response(ReportSummary(page, many=True).data)


class TrackReport(PrivateView):
    def get(self, request, pk):
        return Response(ReportDetail(self.get_report(pk)).data)


class ReportHistory(PrivateView):
    def get(self, request, pk):
        issue = self.get_report(pk)
        pages = ReportPages()
        page = pages.paginate_queryset(
            issue.history.prefetch_related("evidence"), request
        )
        return pages.get_paginated_response(HistoryEntry(page, many=True).data)


class ReportPhoto(PrivateView):
    def perform_content_negotiation(self, request, force=False):
        # FileResponse streams the JPEG. Only errors need the JSON renderer.
        return super().perform_content_negotiation(
            request, force=force or request.accepts("image/jpeg")
        )

    def get(self, request, pk, position):
        issue = self.get_report(pk)
        photo = get_object_or_404(issue.images, position=position)
        return self.serve(photo.object_key, position, photo.content_type)

    def serve(self, key, position, content_type):
        try:
            stream = default_storage.open(key, "rb")
        except FileNotFoundError as exc:
            raise Http404 from exc
        except OSError as exc:
            raise PhotoUnavailable() from exc
        response = FileResponse(
            stream, content_type=content_type, filename=f"photo-{position}.jpg"
        )
        # Report/evidence photos are private: never let a shared cache or
        # the browser store them beyond this authorised response.
        response["Cache-Control"] = "private, no-store"
        return response


class EvidencePhoto(ReportPhoto):
    permission_classes = (IsAuthenticated,)

    def get(self, request, pk, evidence_id):
        issue = self.get_report(pk)
        photo = get_object_or_404(
            ResolutionEvidence, event__issue=issue, pk=evidence_id
        )
        return self.serve(photo.object_key, photo.pk, "image/jpeg")
