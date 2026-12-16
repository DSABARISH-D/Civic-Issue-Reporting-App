from django.urls import reverse
from rest_framework import serializers

from config.serializers import InputSerializer
from departments.models import Category

from .models import Issue, Priority, Status, StatusHistory
from .photos import prepare_photo


class ReportNumber(serializers.FloatField):
    def to_internal_value(self, data):
        if isinstance(data, bool):
            self.fail("invalid")
        return super().to_internal_value(data) or 0.0


class ReportText(serializers.CharField):
    def to_internal_value(self, data):
        if not isinstance(data, str):
            self.fail("invalid")
        return super().to_internal_value(data)


class Coordinates(InputSerializer):
    latitude = ReportNumber(min_value=-90, max_value=90)
    longitude = ReportNumber(min_value=-180, max_value=180)


class AddressInput(InputSerializer):
    address = ReportText(min_length=2, max_length=120)


class NearbyInput(Coordinates):
    category = serializers.SlugField(max_length=50, required=False)
    status = serializers.ChoiceField(choices=Status.choices, required=False)
    radius_m = serializers.IntegerField(min_value=1, max_value=5000, default=2000)
    page = serializers.IntegerField(min_value=1, required=False)
    page_size = serializers.IntegerField(min_value=1, max_value=100, required=False)


class PhotoInput(InputSerializer):
    def to_internal_value(self, data):
        if hasattr(data, "lists"):
            for name, values in data.lists():
                if name != "images" and len(values) > 1:
                    raise serializers.ValidationError({name: "Supply one value."})
        return super().to_internal_value(data)

    def validate_images(self, uploads):
        return [prepare_photo(upload) for upload in uploads]


class ReportInput(Coordinates, PhotoInput):
    category = serializers.SlugField(max_length=50)
    category_hint = serializers.CharField(
        max_length=1024, required=False, allow_blank=True
    )
    title = ReportText(max_length=120)
    description = ReportText(max_length=2000)
    address = ReportText(max_length=500, required=False, allow_blank=True)
    accuracy_m = ReportNumber(min_value=0, required=False, allow_null=True)
    images = serializers.ListField(
        child=serializers.FileField(), max_length=3, required=False
    )

    def validate_category(self, slug):
        try:
            return Category.objects.get(slug=slug)
        except Category.DoesNotExist as exc:
            raise serializers.ValidationError("Choose a listed category.") from exc


def receipt(issue):
    # A later retry gets the original submission state, even after a repair.
    return {
        "id": issue.pk,
        "ticket_number": issue.ticket_number,
        "status": Status.SUBMITTED,
        "priority": Priority.MEDIUM,
        "version": 1,
        "created_at": issue.created_at,
    }


class ReportSummary(serializers.ModelSerializer):
    category = serializers.CharField(source="category.slug")

    class Meta:
        model = Issue
        fields = (
            "id",
            "ticket_number",
            "category",
            "title",
            "address",
            "status",
            "priority",
            "version",
            "created_at",
            "updated_at",
        )


class ReportDetail(ReportSummary):
    original_status = serializers.CharField(
        source="duplicate_of.status", allow_null=True
    )
    feedback = serializers.SerializerMethodField()
    ward = serializers.CharField(source="ward.name", allow_null=True, read_only=True)
    longitude = serializers.FloatField(source="location.x")
    latitude = serializers.FloatField(source="location.y")
    images = serializers.SerializerMethodField()

    class Meta(ReportSummary.Meta):
        fields = (
            *ReportSummary.Meta.fields,
            "description",
            "latitude",
            "longitude",
            "accuracy_m",
            "ward",
            "resolved_at",
            "original_status",
            "feedback",
            "images",
        )

    def get_feedback(self, issue):
        if hasattr(issue, "feedback"):
            return {"rating": issue.feedback.rating, "comment": issue.feedback.comment}
        return None

    def get_images(self, issue):
        return [
            reverse("report-photo", args=[issue.pk, image.position])
            for image in issue.images.all()
        ]


class HistoryEntry(serializers.ModelSerializer):
    class Meta:
        model = StatusHistory
        fields = ("version", "previous_status", "status", "public_note", "created_at")

    def to_representation(self, event):
        data = super().to_representation(event)
        if event.status == Status.RESOLVED:
            data["evidence"] = [
                reverse("ticket-evidence", args=[event.issue_id, photo.pk])
                for photo in event.evidence.all()
            ]
        return data
