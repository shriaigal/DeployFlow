import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, mapped_column

JsonType = JSON().with_variant(JSONB(), "postgresql")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


def pk():
    return mapped_column(Uuid, primary_key=True, default=uuid.uuid4)


def ts():
    return mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


def ts_null():
    return mapped_column(DateTime(timezone=True), nullable=True)
