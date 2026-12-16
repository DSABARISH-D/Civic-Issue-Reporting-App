from django.urls import path

from .views import Notifications, ReadNotification

urlpatterns = [
    path("notifications/", Notifications.as_view(), name="notifications"),
    path(
        "notifications/<int:pk>/read/",
        ReadNotification.as_view(),
        name="notification-read",
    ),
]
