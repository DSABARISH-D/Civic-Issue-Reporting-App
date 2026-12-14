import uuid

from django.contrib.gis.db import models


class Department(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.SlugField(unique=True)
    name = models.CharField(max_length=120)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.name


class Category(models.Model):
    slug = models.SlugField(unique=True)
    name_en = models.CharField(max_length=100)
    name_ta = models.CharField(max_length=100)
    default_department = models.ForeignKey(
        Department, on_delete=models.PROTECT, null=True, blank=True
    )

    def __str__(self):
        return self.name_en


class Ward(models.Model):
    code = models.SlugField(unique=True)
    name = models.CharField(max_length=120)
    boundary = models.MultiPolygonField(srid=4326)

    def __str__(self):
        return self.name


class Landmark(models.Model):
    name = models.CharField(max_length=120, unique=True)
    address = models.CharField(max_length=200)
    location = models.PointField(srid=4326, geography=True)

    def __str__(self):
        return self.name
