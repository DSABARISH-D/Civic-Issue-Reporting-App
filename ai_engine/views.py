from django.conf import settings
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from rest_framework import serializers
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from accounts.limits import check_limit
from departments.models import Category
from issues.duplicates import find_duplicate_candidates
from issues.models import Issue
from issues.photos import prepare_photo
from issues.queue import QueueAccess
from issues.serializers import PhotoInput
from issues.urgency import suggest_for_issue
from issues.views import PrivateView, UploadLimits

from .choices import sign_hint
from .classifier import suggest


class CategoryPhoto(PhotoInput):
    photo = serializers.FileField()

    def validate_photo(self, upload):
        return prepare_photo(upload)


class SuggestCategory(UploadLimits, PrivateView):
    parser_classes = (MultiPartParser,)

    def post(self, request):
        check_limit(request, 30)
        form = CategoryPhoto(data=request.data)
        form.is_valid(raise_exception=True)
        photo = form.validated_data["photo"]
        suggestion = suggest(photo.data, settings.CIVIC_CATEGORY_MODEL)
        if (
            not suggestion
            or not Category.objects.filter(slug=suggestion["category"]).exists()
        ):
            return Response({"suggestion": None})
        return Response(
            {
                "suggestion": suggestion,
                "category_hint": sign_hint(request.user, photo, suggestion),
            }
        )


class DuplicateInput(serializers.Serializer):
    issue_id = serializers.UUIDField()
    limit = serializers.IntegerField(min_value=1, max_value=20, required=False, default=5)


@method_decorator(never_cache, name="dispatch")
class DuplicateCandidates(UploadLimits, PrivateView):
    """Staff-only duplicate suggestions. Never links or closes anything."""

    permission_classes = (QueueAccess,)

    def post(self, request):
        check_limit(request, 60)
        form = DuplicateInput(data=request.data)
        form.is_valid(raise_exception=True)
        issue = get_object_or_404(
            Issue.objects.visible_to(request.user).prefetch_related("images"),
            pk=form.validated_data["issue_id"],
        )
        return Response(
            {
                "issue_id": str(issue.pk),
                "ticket_number": issue.ticket_number,
                "candidates": find_duplicate_candidates(
                    issue, request.user, limit=form.validated_data["limit"]
                ),
            }
        )


class UrgencyInput(serializers.Serializer):
    issue_id = serializers.UUIDField()


@method_decorator(never_cache, name="dispatch")
class UrgencySuggestion(UploadLimits, PrivateView):
    """Staff-only urgency suggestion. Never changes the priority itself."""

    permission_classes = (QueueAccess,)

    def post(self, request):
        check_limit(request, 60)
        form = UrgencyInput(data=request.data)
        form.is_valid(raise_exception=True)
        issue = get_object_or_404(
            Issue.objects.visible_to(request.user).select_related("category"),
            pk=form.validated_data["issue_id"],
        )
        return Response(suggest_for_issue(issue))
