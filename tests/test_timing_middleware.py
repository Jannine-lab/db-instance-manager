import logging
import time

import pytest
from django.http import HttpResponse
from django.test import RequestFactory

from core.middleware import RequestTimingMiddleware


@pytest.mark.django_db
def test_timing_middleware_sets_header_and_logs_info(api_client, caplog):
    with caplog.at_level(logging.INFO, logger="request.timing"):
        resp = api_client.get("/api/v1/departments/")

    assert resp.status_code == 200
    assert RequestTimingMiddleware.HEADER_NAME in resp
    duration = float(resp[RequestTimingMiddleware.HEADER_NAME])
    assert duration >= 0.0

    timing_records = [r for r in caplog.records if r.name == "request.timing"]
    assert len(timing_records) >= 1
    assert "GET /api/v1/departments/ status=200 duration_ms=" in timing_records[-1].getMessage()


def test_timing_middleware_warns_on_slow_request(settings, caplog):
    settings.SLOW_REQUEST_THRESHOLD_MS = 10.0

    def slow_view(_request):
        time.sleep(0.025)
        return HttpResponse("slow ok", status=200)

    middleware = RequestTimingMiddleware(slow_view)
    request = RequestFactory().get("/slow-endpoint/")

    with caplog.at_level(logging.INFO, logger="request.timing"):
        response = middleware(request)

    assert float(response[RequestTimingMiddleware.HEADER_NAME]) >= 10.0
    warnings = [r for r in caplog.records if r.name == "request.timing" and r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert "[SLOW REQUEST]" in warnings[0].getMessage()


def test_timing_middleware_logs_even_when_view_raises(caplog):
    def failing_view(_request):
        raise RuntimeError("boom")

    middleware = RequestTimingMiddleware(failing_view)
    request = RequestFactory().get("/boom/")

    with caplog.at_level(logging.INFO, logger="request.timing"):
        with pytest.raises(RuntimeError, match="boom"):
            middleware(request)

    timing_records = [r for r in caplog.records if r.name == "request.timing"]
    assert len(timing_records) == 1
    assert "GET /boom/ status=500 duration_ms=" in timing_records[0].getMessage()
