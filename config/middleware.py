import logging
from time import perf_counter
from uuid import uuid4

logger = logging.getLogger("civicconnect.requests")


def request_log(get_response):
    def middleware(request):
        request.request_id = uuid4().hex
        started = perf_counter()
        response = get_response(request)
        response["X-Request-ID"] = request.request_id

        status = response.status_code
        data = getattr(response, "data", None)
        code = data.get("code") if status >= 400 and isinstance(data, dict) else None
        logger.log(
            logging.ERROR if status >= 500 else logging.INFO,
            "request_id=%s view=%s status=%d duration_ms=%.1f code=%s",
            request.request_id,
            getattr(request.resolver_match, "view_name", None) or "unknown",
            status,
            (perf_counter() - started) * 1000,
            code or (f"http_{status}" if status >= 400 else "-"),
        )
        return response

    return middleware
