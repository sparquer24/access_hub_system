"""Request logging (app/utils/logging_config.py): one line per request, routine polls left out."""
import logging

import pytest
from flask.logging import default_handler

from app.utils.logging_config import _is_routine_poll


@pytest.mark.parametrize("path", [
    "/api/health",
    "/api/internal/cameras/active",
    "/api/internal/cameras/4d3fb202-83f7-4490-81d8-b2be0edc9beb/heartbeat",
])
def test_routine_polls(path):
    assert _is_routine_poll(path)


@pytest.mark.parametrize("path", [
    "/api/health/stats",
    "/api/internal/cameras/4d3fb202/events",
    "/api/v2/cameras/4d3fb202/heartbeat",
    "/api/v2/notifications",
])
def test_other_requests_are_logged(path):
    assert not _is_routine_poll(path)


def test_flask_default_handler_removed(app):
    # With it, every app.logger line was printed twice (Flask's handler + the root console)
    assert default_handler not in app.logger.handlers


def test_successful_health_check_not_logged(client, caplog):
    with caplog.at_level(logging.INFO):
        client.get("/api/health")
    assert "/api/health" not in caplog.text


def test_other_request_logged(client, caplog):
    with caplog.at_level(logging.INFO):
        client.get("/api/no-such-endpoint")
    assert "/api/no-such-endpoint - 404" in caplog.text
