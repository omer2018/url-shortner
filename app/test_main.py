from datetime import datetime

import pytest
from fastapi.testclient import TestClient

import app.sqlite as sqlite_module
from app.main import app
from app.sqlite import LinkStore


@pytest.fixture
def client(tmp_path):
    previous_store = app.state.link_store
    store = LinkStore(f"sqlite:///{tmp_path / 'test.db'}")
    app.state.link_store = store
    with TestClient(app) as test_client:
        yield test_client
    store.close()
    app.state.link_store = previous_store


def test_health(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_shorten_redirect_and_stats(client):
    response = client.post("/links", json={"url": "https://google.com"})
    assert response.status_code == 200

    body = response.json()
    code = body["code"]
    assert len(code) == 6
    assert body["short_url"] == f"http://localhost:8000/{code}"

    initial_stats = client.get(f"/links/{code}/stats")
    assert initial_stats.status_code == 200
    assert initial_stats.json()["hits"] == 0

    for _ in range(2):
        redirect = client.get(f"/{code}", follow_redirects=False)
        assert redirect.status_code == 307
        assert redirect.headers["location"] == "https://google.com"

    stats = client.get(f"/links/{code}/stats")
    assert stats.status_code == 200
    assert stats.json()["code"] == code
    assert stats.json()["url"] == "https://google.com"
    assert stats.json()["hits"] == 2
    datetime.fromisoformat(stats.json()["created_at"])


def test_unknown_code_returns_404(client):
    response = client.get("/does-not-exist", follow_redirects=False)
    stats_response = client.get("/links/does-not-exist/stats")

    assert response.status_code == 404
    assert stats_response.status_code == 404


@pytest.mark.parametrize(
    "url",
    [
        "ftp://example.com/file",
        "javascript:alert(1)",
        "http-not-a-url",
        "https://",
    ],
)
def test_invalid_urls_return_422(client, url):
    response = client.post("/links", json={"url": url})

    assert response.status_code == 422


@pytest.mark.parametrize("body", [{}, {"not_url": "https://example.com"}, "bad body"])
def test_malformed_body_returns_422(client, body):
    response = client.post("/links", json=body)

    assert response.status_code == 422


def test_duplicate_url_gets_a_new_code(client):
    first = client.post("/links", json={"url": "https://example.com"})
    second = client.post("/links", json={"url": "https://example.com"})

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["code"] != second.json()["code"]


def test_code_collision_is_retried(client, monkeypatch):
    generated_codes = iter(["same12", "same12", "other3"])
    monkeypatch.setattr(sqlite_module, "token_urlsafe", lambda _: next(generated_codes))

    first = client.post("/links", json={"url": "https://first.example"})
    second = client.post("/links", json={"url": "https://second.example"})

    assert first.json()["code"] == "same12"
    assert second.json()["code"] == "other3"
