from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from secrets import token_urlsafe

from sqlalchemy import DateTime, Integer, String, create_engine, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

DEFAULT_DATABASE_URL = f"sqlite:///{Path(__file__).with_name('short_urls.db')}"


class Base(DeclarativeBase):
    pass


class ShortUrl(Base):
    __tablename__ = "short_urls"

    id: Mapped[int] = mapped_column(primary_key=True)
    short_code: Mapped[str] = mapped_column(String(6), unique=True, index=True)
    url: Mapped[str] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    hits: Mapped[int] = mapped_column(Integer, default=0)


@dataclass(frozen=True)
class Link:
    code: str
    url: str
    hits: int
    created_at: datetime


class LinkStore:
    """SQLite-backed storage that keeps persistence out of the API layer."""

    def __init__(self, database_url: str = DEFAULT_DATABASE_URL) -> None:
        self.engine = create_engine(
            database_url, connect_args={"check_same_thread": False}
        )
        self._session = sessionmaker(bind=self.engine, expire_on_commit=False)
        Base.metadata.create_all(self.engine)

    @staticmethod
    def _to_link(row: ShortUrl) -> Link:
        return Link(
            code=row.short_code,
            url=row.url,
            hits=row.hits,
            created_at=row.created_at,
        )

    def create(self, url: str) -> Link:
        # token_urlsafe(4) produces six URL-safe characters (~2^32 codes).
        # The unique constraint closes the race between checking and inserting.
        while True:
            row = ShortUrl(short_code=token_urlsafe(4), url=url)
            with self._session() as db:
                try:
                    db.add(row)
                    db.commit()
                    return self._to_link(row)
                except IntegrityError:
                    db.rollback()

    def get(self, code: str) -> Link | None:
        with self._session() as db:
            row = db.scalar(select(ShortUrl).where(ShortUrl.short_code == code))
            return self._to_link(row) if row is not None else None

    def increment_hits_and_get_url(self, code: str) -> str | None:
        with self._session() as db:
            url = db.scalar(
                update(ShortUrl)
                .where(ShortUrl.short_code == code)
                .values(hits=ShortUrl.hits + 1)
                .returning(ShortUrl.url)
            )
            db.commit()
            return url

    def close(self) -> None:
        self.engine.dispose()