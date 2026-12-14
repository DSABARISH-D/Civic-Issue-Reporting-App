from django.urls import path

from . import map_views, views

urlpatterns = [
    path("categories/", views.Categories.as_view(), name="categories"),
    path("locations/search/", map_views.SearchAddress.as_view(), name="search-address"),
    path("locations/lookup/", map_views.LookupPoint.as_view(), name="lookup-point"),
    path("issues/nearby/", map_views.Nearby.as_view(), name="nearby"),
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
