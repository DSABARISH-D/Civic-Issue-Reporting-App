from django.urls import path

from . import views

urlpatterns = [
    path("categories/", views.Categories.as_view(), name="categories"),
    path("issues/", views.SubmitReport.as_view(), name="submit-report"),
    path("issues/mine/", views.MyReports.as_view(), name="my-reports"),
    path("issues/<uuid:pk>/", views.TrackReport.as_view(), name="report-detail"),
    path(
        "issues/<uuid:pk>/history/",
        views.ReportHistory.as_view(),
        name="report-history",
    ),
    path(
        "issues/<uuid:pk>/images/<int:position>/",
        views.ReportPhoto.as_view(),
        name="report-photo",
    ),
]
