from urllib.parse import urlencode

from django.conf import settings
from django.contrib.staticfiles import finders
from django.db import InterfaceError, OperationalError
from django.http import FileResponse, Http404, HttpResponse
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import Resolver404, resolve, reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from accounts.models import User
from departments.models import Category
from notifications.models import resident_updates

from .models import Issue, Priority, Status

TEXT = {
    "en": {
        "language": "தமிழ்",
        "language_code": "ta",
        "home": "Home",
        "report": "Report an issue",
        "reports": "My reports",
        "notifications": "Updates",
        "account": "Account",
        "help": "Help",
        "privacy": "Privacy",
        "sign_in": "Sign in",
        "sign_out": "Sign out",
        "demo": "Demo municipality",
        "skip": "Skip to content",
        "unavailable": "The service is temporarily unavailable. Please try again.",
        "not_citizen": "This page is for resident accounts.",
    },
    "ta": {
        "language": "English",
        "language_code": "en",
        "home": "முகப்பு",
        "report": "புகார் அளிக்க",
        "reports": "என் புகார்கள்",
        "notifications": "புதுப்பிப்புகள்",
        "account": "கணக்கு",
        "help": "உதவி",
        "privacy": "தனியுரிமை",
        "sign_in": "உள்நுழைக",
        "sign_out": "வெளியேறு",
        "demo": "மாதிரி நகராட்சி",
        "skip": "உள்ளடக்கத்திற்குச் செல்க",
        "unavailable": "சேவை தற்காலிகமாக கிடைக்கவில்லை. மீண்டும் முயலவும்.",
        "not_citizen": "இந்தப் பக்கம் குடியிருப்பாளர் கணக்குகளுக்கானது.",
    },
}

STATUS_TEXT = {
    "ta": {
        Status.SUBMITTED: "சமர்ப்பிக்கப்பட்டது",
        Status.UNDER_REVIEW: "பரிசீலனையில்",
        Status.VERIFIED: "சரிபார்க்கப்பட்டது",
        Status.ASSIGNED: "ஒதுக்கப்பட்டது",
        Status.IN_PROGRESS: "பணி நடைபெறுகிறது",
        Status.RESOLVED: "சரிசெய்யப்பட்டது",
        Status.CLOSED: "முடிக்கப்பட்டது",
        Status.REJECTED: "நிராகரிக்கப்பட்டது",
        Status.DUPLICATE: "ஒரே புகார்",
    }
}
PRIORITY_TEXT = {
    "ta": {
        Priority.LOW: "குறைவு",
        Priority.MEDIUM: "நடுத்தரம்",
        Priority.HIGH: "அதிகம்",
        Priority.CRITICAL: "மிக அவசரம்",
    }
}


def page_language(request):
    requested = request.GET.get("lang")
    if requested in TEXT:
        return requested
    user = request.user
    if user.is_authenticated and user.language in TEXT:
        return user.language
    return "en"


def page_context(request, page, **extra):
    lang = page_language(request)
    unread = 0
    if request.user.is_authenticated and request.user.role == User.Role.CITIZEN:
        try:
            unread = resident_updates(request.user).filter(read_at=None).count()
        except (OperationalError, InterfaceError):
            pass
    return {
        "page": page,
        "lang": lang,
        "t": TEXT[lang],
        "csrf": get_token(request),
        "unread": unread,
        **extra,
    }


def citizen_or_account(request):
    user = request.user
    if not user.is_authenticated:
        query = urlencode({"next": request.path, "lang": page_language(request)})
        return redirect(f"{reverse('account-page')}?{query}")
    if not user.is_active or user.role != User.Role.CITIZEN:
        return render(
            request,
            "issues/message.html",
            page_context(
                request,
                "account",
                title=TEXT[page_language(request)]["account"],
                message=TEXT[page_language(request)]["not_citizen"],
            ),
            status=403,
        )
    return None


def status_name(issue, lang):
    if lang == "ta":
        return STATUS_TEXT["ta"][issue.status]
    return issue.get_status_display()


def issue_rows(issues, lang):
    return [
        {"issue": issue, "status_name": status_name(issue, lang)} for issue in issues
    ]


@never_cache
@require_safe
def home(request):
    lang = page_language(request)
    recent = []
    unavailable = False
    if request.user.is_authenticated and request.user.role == User.Role.CITIZEN:
        try:
            recent = issue_rows(
                Issue.objects.visible_to(request.user)
                .select_related("category")
                .order_by("-updated_at")[:3],
                lang,
            )
        except (OperationalError, InterfaceError):
            unavailable = True
    return render(
        request,
        "issues/home.html",
        page_context(request, "home", recent=recent, unavailable=unavailable),
    )


@never_cache
@require_safe
def account_page(request):
    path = request.GET.get("next", "/")
    try:
        match = resolve(path)
    except Resolver404:
        path = "/"
    else:
        if match.url_name not in {
            "report-page",
            "report-page-detail",
            "reports-page",
            "notifications-page",
        }:
            path = "/"
    return render(
        request,
        "issues/account.html",
        page_context(request, "account", next_path=path),
    )


@never_cache
@require_safe
def report_page(request):
    denied = citizen_or_account(request)
    if denied:
        return denied
    try:
        categories = list(Category.objects.order_by("name_en"))
    except (OperationalError, InterfaceError):
        categories = []
    return render(
        request,
        "issues/report.html",
        page_context(
            request,
            "report",
            categories=categories,
            suggestions_enabled=bool(settings.CIVIC_CATEGORY_MODEL),
        ),
    )


@never_cache
@require_safe
def reports_page(request):
    denied = citizen_or_account(request)
    if denied:
        return denied
    lang = page_language(request)
    unavailable = False
    try:
        rows = issue_rows(
            Issue.objects.visible_to(request.user)
            .select_related("category")
            .order_by("-updated_at"),
            lang,
        )
    except (OperationalError, InterfaceError):
        rows, unavailable = [], True
    return render(
        request,
        "issues/reports.html",
        page_context(request, "reports", rows=rows, unavailable=unavailable),
    )


@never_cache
@require_safe
def report_detail_page(request, pk):
    denied = citizen_or_account(request)
    if denied:
        return denied
    issue = get_object_or_404(
        Issue.objects.visible_to(request.user)
        .select_related("category", "ward", "duplicate_of")
        .prefetch_related("images", "history__evidence"),
        pk=pk,
    )
    lang = page_language(request)
    history = [
        {
            "event": event,
            "status_name": status_name(event, lang),
        }
        for event in issue.history.all()
    ]
    return render(
        request,
        "issues/report_detail.html",
        page_context(
            request,
            "reports",
            issue=issue,
            status_name=status_name(issue, lang),
            priority_name=(
                PRIORITY_TEXT["ta"][issue.priority]
                if lang == "ta"
                else issue.get_priority_display()
            ),
            original_status_name=(
                status_name(issue.duplicate_of, lang) if issue.duplicate_of_id else ""
            ),
            history=history,
        ),
    )


@never_cache
@require_safe
def notifications_page(request):
    denied = citizen_or_account(request)
    if denied:
        return denied
    lang = page_language(request)
    unavailable = False
    try:
        updates = list(resident_updates(request.user)[:100])
    except (OperationalError, InterfaceError):
        updates, unavailable = [], True
    rows = [
        {
            "update": update,
            "status_name": status_name(update.event, lang),
        }
        for update in updates
    ]
    return render(
        request,
        "issues/notifications.html",
        page_context(request, "notifications", updates=rows, unavailable=unavailable),
    )


@never_cache
@require_safe
def help_page(request):
    return render(request, "issues/help.html", page_context(request, "help"))


@never_cache
@require_safe
def privacy_page(request):
    return render(request, "issues/privacy.html", page_context(request, "privacy"))


@require_safe
def offline_page(request):
    """Generic offline fallback. Contains no account or report data."""
    return render(request, "issues/offline.html")


@require_safe
def service_worker(request):
    """Serve the service worker from the root so its scope covers the site."""
    path = finders.find("issues/sw.js")
    if not path:
        raise Http404
    response = FileResponse(open(path, "rb"), content_type="text/javascript")
    response["Service-Worker-Allowed"] = "/"
    response["Cache-Control"] = "no-cache"
    return response


@require_safe
def app_icon(request, name):
    """Serve a generated PWA icon (192/512, optional maskable variant)."""
    from .icons import icon_png

    sizes = {"icon-192.png": (192, False), "icon-512.png": (512, False),
             "icon-maskable-512.png": (512, True)}
    if name not in sizes:
        raise Http404
    size, maskable = sizes[name]
    response = HttpResponse(icon_png(size, maskable), content_type="image/png")
    response["Cache-Control"] = "public, max-age=31536000, immutable"
    return response
