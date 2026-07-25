from fastapi import BackgroundTasks, FastAPI
from pydantic import BaseModel
from secrets import token_urlsafe
from fastapi.responses import RedirectResponse
from fastapi import HTTPException
from sqlite import Base, engine, get_db
from sqlalchemy import Column, Integer, String, update
from cachetools import TTLCache
from datetime import datetime
from sqlalchemy import DateTime
cache = TTLCache[str, str](maxsize=1000, ttl=60*60*5) # 5 hours

app = FastAPI()

CODE_LENGTH = 7

class ShortUrl(Base):
    __tablename__ = "short_urls"
    id = Column(Integer, primary_key=True, index=True)
    short_code = Column(String, index=True)
    url = Column(String)
    created_at = Column(DateTime, default=datetime.now)
    redirects = Column(Integer, default=0)

Base.metadata.create_all(bind=engine)

class ShortenRequest(BaseModel):
    url: str

@app.get("/health")
def health():
    return {"status": "ok"}

@app.post("/shorten")
def shorten(body: ShortenRequest):
    url = body.url
    if not url.startswith("http"):
        raise ValueError("URL must start with http or https")
    # we do want the same URL to be shortened to a different short code
    short_code = token_urlsafe(CODE_LENGTH)
    with get_db() as db:
        while db.query(ShortUrl).filter(ShortUrl.short_code == short_code).first():
            short_code = token_urlsafe(CODE_LENGTH)
        db.add(ShortUrl(short_code=short_code, url=url))
        db.commit()


    cache[short_code] = url
    return {"short_url": f"http://localhost:8000/{short_code}"}

def _record_redirect(short_code: str) -> None:
    with get_db() as db:
        db.execute(
            update(ShortUrl)
            .where(ShortUrl.short_code == short_code)
            .values(redirects=ShortUrl.redirects + 1)
        )
        db.commit()

@app.get("/{short_code}")
def redirect_to_url(short_code: str, background_tasks: BackgroundTasks):
    if short_code in cache:
        print(f"Cache hit for {short_code}")
        background_tasks.add_task(_record_redirect, short_code)
        return RedirectResponse(cache[short_code])

    with get_db() as db:
        result = db.execute(
            update(ShortUrl)
            .where(ShortUrl.short_code == short_code)
            .values(redirects=ShortUrl.redirects + 1)
            .returning(ShortUrl.url)
        )
        row = result.first()
        db.commit()
        if not row:
            raise HTTPException(status_code=404, detail="Short URL not found")
        url = row.url
    cache[short_code] = url
    return RedirectResponse(url)

@app.get("/stats/{short_code}")
def get_stats(short_code: str):
    with get_db() as db:
        short_url = db.query(ShortUrl).filter(ShortUrl.short_code == short_code).first()
    if not short_url:
        raise HTTPException(status_code=404, detail="Short URL not found")
    days_since_creation = (datetime.now() - short_url.created_at).days
    if days_since_creation == 0:
        days_since_creation = 1
    short_url.average_redirects = short_url.redirects / days_since_creation
    return {"redirects": short_url.redirects, "created_at": (short_url.created_at).strftime("%Y-%m-%d"), "average_daily_redirects": round(short_url.average_redirects, 2)}