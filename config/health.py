from django.db import Error, connection
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
)
from rest_framework.exceptions import APIException
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.status import HTTP_503_SERVICE_UNAVAILABLE


class NotReady(APIException):
    status_code = HTTP_503_SERVICE_UNAVAILABLE
    default_code = "not_ready"
    default_detail = "Service temporarily unavailable."


@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def health(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT PostGIS_Version()")
            cursor.fetchone()
    except Error:
        raise NotReady() from None
    return Response({"status": "ok"})
