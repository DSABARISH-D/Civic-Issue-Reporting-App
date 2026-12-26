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

        duration_ms = (perf_counter() - started) * 1000
        if duration_ms >= 1000:
            logger.warning(
                "slow_request request_id=%s view=%s duration_ms=%.1f",
                request.request_id,
                getattr(request.resolver_match, "view_name", None) or "unknown",
                duration_ms,
            )
        status = response.status_code
        data = getattr(response, "data", None)
        code = data.get("code") if status >= 400 and isinstance(data, dict) else None
        logger.log(
            logging.ERROR if status >= 500 else logging.INFO,
            "request_id=%s view=%s status=%d duration_ms=%.1f code=%s",
            request.request_id,
            getattr(request.resolver_match, "view_name", None) or "unknown",
            status,
            duration_ms,
            code or (f"http_{status}" if status >= 400 else "-"),
        )
        return response

    return middleware


# The site serves only its own scripts, styles and images (Leaflet is local,
# map tiles are disabled), so a strict same-origin policy is safe. The map
# picker is a same-origin iframe, hence frame-src/frame-ancestors 'self'.
CONTENT_SECURITY_POLICY = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self'",
        "img-src 'self' data:",
        "font-src 'self'",
        "connect-src 'self'",
        "frame-src 'self'",
        "frame-ancestors 'self'",
        "worker-src 'self'",
        "manifest-src 'self'",
        "base-uri 'self'",
        "form-action 'self'",
        "object-src 'none'",
    ]
)

# Geolocation is used by the map picker; everything else sensitive is off.
PERMISSIONS_POLICY = (
    "geolocation=(self), camera=(), microphone=(), payment=(), usb=(), "
    "accelerometer=(), gyroscope=(), magnetometer=()"
)


def security_headers(get_response):
    def middleware(request):
        response = get_response(request)
        response.setdefault("Content-Security-Policy", CONTENT_SECURITY_POLICY)
        response.setdefault("Permissions-Policy", PERMISSIONS_POLICY)
        response.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        response.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        response.setdefault("X-Content-Type-Options", "nosniff")
        return response

    return middleware


def static_cache_headers(get_response):
    """Long-lived caching for versioned-by-deploy static assets.

    Static files change only on deploy; a day of browser caching with
    stale-while-revalidate keeps repeat visits fast on free hosting.
    Only /static/ is touched — pages and API responses keep their own
    (usually never-cache) policy.
    """

    def middleware(request):
        response = get_response(request)
        if request.path.startswith("/static/") and response.status_code == 200:
            response.setdefault(
                "Cache-Control",
                "public, max-age=86400, stale-while-revalidate=604800",
            )
        return response

    return middleware
