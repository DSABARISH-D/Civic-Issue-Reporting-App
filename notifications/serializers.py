from rest_framework import serializers

from config.serializers import InputSerializer


class NotificationFilter(InputSerializer):
    unread = serializers.BooleanField(required=False)
