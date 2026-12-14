from django.http import JsonResponse
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.views import exception_handler


class NotReady(APIException):
    status_code = 503
    default_code = "not_ready"
    default_detail = "Service temporarily unavailable."


def api_exception(exc, context):
    response = exception_handler(exc, context)
    if response is None:
        return None

    data = response.data
    if (
        not isinstance(exc, ValidationError)
        and isinstance(data, dict)
        and "detail" in data
    ):
        detail = data["detail"]
        response.data = {
            "code": getattr(detail, "code", "request_error"),
            "message": str(detail),
            "fields": {},
        }
    else:
        response.data = {
            "code": "invalid_input",
            "message": "Check the submitted fields.",
            "fields": data if isinstance(data, dict) else {"non_field_errors": data},
        }
    return response


def not_found(request, exception):
    return JsonResponse(
        {"code": "not_found", "message": "Page not found.", "fields": {}}, status=404
    )


def server_error(request):
    return JsonResponse(
        {"code": "server_error", "message": "Something went wrong.", "fields": {}},
        status=500,
    )


def csrf_failure(request, reason=""):
    return JsonResponse(
        {
            "code": "csrf_failed",
            "message": "Refresh the CSRF token and retry.",
            "fields": {},
        },
        status=403,
    )
