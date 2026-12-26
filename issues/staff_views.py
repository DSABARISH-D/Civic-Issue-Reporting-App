from django.conf import settings
from django.core.paginator import Paginator
from django.db import InterfaceError, OperationalError
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.limits import check_limit
from accounts.models import User
from config.errors import NotReady
from departments.models import Category, Department, Ward

from .models import OPEN_STATUSES, Priority, Status
from .queue import (
    QueueAccess,
    QueueItem,
    can_view_queue,
    filtered_queue,
    queue_items,
    suggested_department,
)
from .repairs import ChangeStatus, RateRepair, Reopen, Resolve
from .routing import change_ticket
from .serializers import HistoryEntry
from .urgency import suggest_for_issue
from .views import IsCitizen, ReportPhoto, UploadLimits


def worker_name(worker):
    return worker.get_full_name() or f"Worker {str(worker.pk)[:8]}"


def worker_options(user, ticket):
    if user.role == User.Role.WORKER or not ticket.department_id:
        return []
    if ticket.status != Status.VERIFIED and not (
        user.role == User.Role.ADMIN
        and ticket.status in (Status.ASSIGNED, Status.IN_PROGRESS)
    ):
        return []
    workers = (
        User.objects.filter(
            department_id=ticket.department_id,
            department__is_active=True,
            role=User.Role.WORKER,
            is_active=True,
        )
        .exclude(pk=ticket.assigned_to)
        .order_by("first_name", "last_name", "pk")
    )
    return [{"id": worker.pk, "name": worker_name(worker)} for worker in workers]


def photo_urls(ticket):
    return [
        reverse("staff-photo", args=[ticket.pk, image.position])
        for image in ticket.images.all()
    ]


class StaffPhoto(ReportPhoto):
    permission_classes = (QueueAccess,)


@method_decorator(never_cache, name="dispatch")
class StaffView(APIView):
    permission_classes = (QueueAccess,)
    parser_classes = (JSONParser,)

    def handle_exception(self, exc):
        if isinstance(exc, (OperationalError, InterfaceError)):
            exc = NotReady()
        return super().handle_exception(exc)


class StaffDetail(StaffView):
    def get(self, request, pk):
        ticket = get_object_or_404(queue_items(request.user), pk=pk)
        item = QueueItem(ticket, context={"user": request.user})
        return Response(
            {
                **item.data,
                "description": ticket.description,
                "latitude": ticket.location.y,
                "longitude": ticket.location.x,
                "images": photo_urls(ticket),
                "workers": worker_options(request.user, ticket),
                "resolved_at": ticket.resolved_at,
                "urgency": suggest_for_issue(ticket),
                "history": HistoryEntry(
                    ticket.history.prefetch_related("evidence"), many=True
                ).data,
            }
        )


class TicketAction(StaffView):
    form_class = None

    def get_permissions(self):
        if self.form_class is RateRepair:
            return [IsCitizen()]
        if self.form_class in (ChangeStatus, Reopen):
            return [(QueueAccess | IsCitizen)()]
        return super().get_permissions()

    def post(self, request, pk):
        check_limit(request, 60, identity=f"user:{request.user.pk}")
        form = self.form_class(data=request.data)
        form.is_valid(raise_exception=True)
        issue = change_ticket(
            pk=pk, user=request.user, form=form, request_id=request.request_id
        )
        return Response(
            {"id": issue.pk, "status": issue.status, "version": issue.version}
        )


class ResolveTicket(UploadLimits, TicketAction):
    parser_classes = (MultiPartParser,)
    form_class = Resolve


@never_cache
@require_safe
def queue_page(request):
    user = request.user
    if not can_view_queue(user):
        return render(
            request,
            "issues/queue.html",
            {"signed_in": user.is_authenticated},
            status=403 if user.is_authenticated else 200,
        )

    params = {k: v for k, v in request.GET.items() if v}
    selected = params.pop("ticket", None)
    try:
        reports, filters = filtered_queue(user, params)
    except ValidationError:
        return render(request, "issues/queue.html", {"invalid": True}, status=400)

    pages = Paginator(reports, filters.get("page_size", 20))
    page = pages.get_page(filters.get("page", 1))
    tickets = list(page)
    ticket = next((row for row in tickets if str(row.pk) == selected), None)
    if tickets and selected is None:
        ticket = tickets[0]

    admin = user.role == User.Role.ADMIN
    teams = Department.objects.filter(is_active=True).order_by("name")
    if not admin:
        teams = teams.filter(pk=user.department_id)
    context = {
        "staff": user,
        "admin": admin,
        "worker": user.role == User.Role.WORKER,
        "teams": teams,
        "categories": Category.objects.order_by("name_en"),
        "wards": Ward.objects.order_by("name"),
        "priorities": Priority.choices,
        "statuses": Status.choices,
        "filters": request.GET,
        "page": page,
        "tickets": tickets,
        "ticket": ticket,
    }
    if ticket:
        if ticket.assigned_to:
            context["assigned_name"] = worker_name(
                User.objects.get(pk=ticket.assigned_to)
            )
        context.update(
            events=ticket.history.prefetch_related("evidence").order_by("-version"),
            admin_closure=admin and settings.ALLOW_ADMIN_CLOSURE,
            images=photo_urls(ticket),
            workers=worker_options(user, ticket),
            suggestion=suggested_department(ticket) if admin else None,
            can_route=admin
            and ticket.status
            in (Status.SUBMITTED, Status.UNDER_REVIEW, Status.VERIFIED),
            can_prioritize=admin and ticket.status in OPEN_STATUSES,
            urgency=suggest_for_issue(ticket),
        )
    return render(request, "issues/queue.html", context)
