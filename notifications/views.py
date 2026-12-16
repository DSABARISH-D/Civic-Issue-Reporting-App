from django.db.models.functions import Coalesce
from django.http import Http404
from django.utils import timezone
from rest_framework.response import Response

from issues.views import PrivateView

from .models import resident_updates
from .serializers import NotificationFilter


class Notifications(PrivateView):
    def get(self, request):
        form = NotificationFilter(data=request.query_params)
        form.is_valid(raise_exception=True)
        updates = resident_updates(request.user)
        if form.validated_data.get("unread"):
            updates = updates.filter(read_at=None)
        count = updates.count()
        return Response(
            {
                "count": count,
                "results": [
                    {
                        "id": update.pk,
                        "ticket_number": update.event.issue.ticket_number,
                        "issue_id": update.event.issue_id,
                        "status": update.event.status,
                        "public_note": update.event.public_note,
                        "created_at": update.event.created_at,
                        "read_at": update.read_at,
                    }
                    for update in updates[:100]
                ],
            }
        )


class ReadNotification(PrivateView):
    def post(self, request, pk):
        updates = resident_updates(request.user).filter(pk=pk)
        if not updates.update(read_at=Coalesce("read_at", timezone.now())):
            raise Http404
        return Response(status=204)
