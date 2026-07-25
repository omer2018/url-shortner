from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, HttpUrl, TypeAdapter, field_validator

from .sqlite import LinkStore

app = FastAPI()
app.state.link_store = LinkStore()

url_validator = TypeAdapter(HttpUrl)

class ShortenRequest(BaseModel):
    url: str

    @field_validator("url")
    @classmethod
    def validate_http_url(cls, value: str) -> str:
        url_validator.validate_python(value)
        return value


def _store(request: Request) -> LinkStore:
    return request.app.state.link_store


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}

@app.post("/links")
def shorten(body: ShortenRequest, request: Request) -> dict[str, str]:
    link = _store(request).create(body.url)
    return {
        "code": link.code,
        "short_url": f"http://localhost:8000/{link.code}",
    }


@app.get("/links/{code}/stats")
def get_stats(code: str, request: Request) -> dict[str, Any]:
    link = _store(request).get(code)
    if link is None:
        raise HTTPException(status_code=404, detail="Short URL not found")
    return {
        "code": link.code,
        "url": link.url,
        "hits": link.hits,
        "created_at": link.created_at.isoformat(),
    }


@app.get("/{code}")
def redirect_to_url(code: str, request: Request) -> RedirectResponse:
    url = _store(request).increment_hits_and_get_url(code)
    if url is None:
        raise HTTPException(status_code=404, detail="Short URL not found")
    return RedirectResponse(url=url, status_code=307)