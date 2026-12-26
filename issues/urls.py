from django.urls import path

from . import analytics_views, map_views, repairs, routing, staff_views, views

urlpatterns = [
    path("categories/", views.Categories.as_view(), name="categories"),
    path(
        "analytics/summary/",
        analytics_views.AnalyticsSummary.as_view(),
        name="analytics-summary",
    ),
    path(
        "analytics/export.csv",
        analytics_views.AnalyticsExport.as_view(),
        name="analytics-export",
    ),
    path("locations/search/", map_views.SearchAddress.as_view(), name="search-address"),
    path("locations/lookup/", map_views.LookupPoint.as_view(), name="lookup-point"),
    path("issues/nearby/", map_views.Nearby.as_view(), name="nearby"),
    path("issues/", views.ReportCollection.as_view(), name="submit-report"),
    path("issues/mine/", views.MyReports.as_view(), name="my-reports"),
    path("queue/<uuid:pk>/", staff_views.StaffDetail.as_view(), name="staff-detail"),
    path(
        "queue/<uuid:pk>/images/<int:position>/",
        staff_views.StaffPhoto.as_view(),
        name="staff-photo",
    ),
    path(
        "issues/<uuid:pk>/resolve/",
        staff_views.ResolveTicket.as_view(),
        name="ticket-resolve",
    ),
    path(
        "issues/<uuid:pk>/evidence/<int:evidence_id>/",
        views.EvidencePhoto.as_view(),
        name="ticket-evidence",
    ),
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

for action, form in (
    ("status", repairs.ChangeStatus),
    ("reopen", repairs.Reopen),
    ("duplicate", repairs.Duplicate),
    ("feedback", repairs.RateRepair),
    ("route", routing.Route),
    ("verify", routing.Verify),
    ("assign", routing.Assign),
    ("priority", routing.ChangePriority),
):
    urlpatterns.append(
        path(
            f"issues/<uuid:pk>/{action}/",
            staff_views.TicketAction.as_view(form_class=form),
            name=f"ticket-{action}",
        )
    )
