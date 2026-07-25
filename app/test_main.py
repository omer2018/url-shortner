from fastapi.testclient import TestClient

from main import app, short_urls

client = TestClient(app)


def test_shorten_and_redirect_happy_path():
    response = client.post("/shorten", json={"url": "https://google.com"})
    assert response.status_code == 200

    short_url = response.json()["short_url"]
    short_code = short_url.rsplit("/", 1)[-1]
    assert short_urls[short_code] == "https://google.com"

    redirect_response = client.get(f"/{short_code}", follow_redirects=False)
    assert redirect_response.status_code == 307
    assert redirect_response.headers["location"] == "https://google.com"


def test_redirect_unknown_code_returns_404():
    response = client.get("/does-not-exist", follow_redirects=False)
    assert response.status_code == 404
