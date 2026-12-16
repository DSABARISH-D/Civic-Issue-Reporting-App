from django.conf import settings
from rest_framework import serializers
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from accounts.limits import check_limit
from departments.models import Category
from issues.photos import prepare_photo
from issues.serializers import PhotoInput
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
