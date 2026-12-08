import logging
import time

from django.conf import settings

logger = logging.getLogger("request.timing")


def _get_client_ip(request) -> str:
    forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR")
    if forwarded_for:
        return forwarded_for.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "-")


class RequestTimingMiddleware:
    """Measure end-to-end HTTP request duration, inject response header, and log timing metrics."""

    HEADER_NAME = "X-Request-Duration-Ms"

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        start = time.perf_counter()
        response = None
        try:
            response = self.get_response(request)
            return response
        finally:
            duration_ms = round((time.perf_counter() - start) * 1000.0, 2)
            status_code = response.status_code if response is not None else 500
            if response is not None:
                response[self.HEADER_NAME] = f"{duration_ms:.2f}"

            threshold_ms = float(getattr(settings, "SLOW_REQUEST_THRESHOLD_MS", 500.0))
            log_extra = {
                "method": request.method,
                "path": request.get_full_path(),
                "status_code": status_code,
                "duration_ms": duration_ms,
                "client_ip": _get_client_ip(request),
            }
            if duration_ms >= threshold_ms:
                logger.warning(
                    "[SLOW REQUEST] %s %s status=%s duration_ms=%.2f client_ip=%s",
                    log_extra["method"],
                    log_extra["path"],
                    log_extra["status_code"],
                    log_extra["duration_ms"],
                    log_extra["client_ip"],
                )
            else:
                logger.info(
                    "%s %s status=%s duration_ms=%.2f client_ip=%s",
                    log_extra["method"],
                    log_extra["path"],
                    log_extra["status_code"],
                    log_extra["duration_ms"],
                    log_extra["client_ip"],
                )
