"""Browser origins when the app, the API and Swagger have their own hosts."""
import pytest

from app.utils.security_config import is_origin_allowed


@pytest.fixture
def split_hosts(monkeypatch):
    monkeypatch.setenv("SERVER_NAME", "accesshub.sparquer.ai")
    monkeypatch.setenv("API_SERVER_NAME", "api.accesshub.sparquer.ai")
    monkeypatch.setenv("DOCS_SERVER_NAME", "docs.accesshub.sparquer.ai")
    monkeypatch.setenv("CORS_ORIGINS", "")


@pytest.mark.parametrize("origin", [
    "https://accesshub.sparquer.ai",        # the web app calling the API host
    "https://docs.accesshub.sparquer.ai",   # Swagger "Try it out"
    "https://api.accesshub.sparquer.ai",
    "http://localhost:3000",
])
def test_own_hosts_are_allowed(split_hosts, origin):
    assert is_origin_allowed(origin)


@pytest.mark.parametrize("origin", [
    "https://evil.example.com", "https://accesshub.sparquer.ai.evil.com",
    "https://xaccesshub.sparquer.ai", "https://other.sparquer.ai",
])
def test_other_sites_are_refused(split_hosts, origin):
    assert not is_origin_allowed(origin)


def test_api_answers_cors_preflight_from_the_app(client, split_hosts):
    # create_app read the origins at start-up; this checks the live CORS layer with them
    res = client.options("/api/health", headers={
        "Origin": "http://localhost:3000", "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "Authorization"})
    assert res.headers.get("Access-Control-Allow-Origin") == "http://localhost:3000"
