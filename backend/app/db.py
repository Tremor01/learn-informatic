from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import DateTime, create_engine, event, func, select
from sqlalchemy.orm import DeclarativeBase, Session, mapped_column
from sqlalchemy.types import TypeDecorator


class UTCDateTime(TypeDecorator):
    impl = DateTime(timezone=True)
    cache_ok = True

    def process_result_value(self, value, dialect):
        if value is not None and value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value


Stamp = Annotated[datetime, mapped_column(UTCDateTime())]


class Base(DeclarativeBase):
    pass


def engine_for(url: str, *, testing: bool = False):
    if not url.startswith('postgresql+psycopg://') and not (testing and url.startswith('sqlite:///')):
        raise ValueError('DATABASE_URL должен использовать postgresql+psycopg')
    engine = create_engine(url, pool_pre_ping=True, hide_parameters=True)
    if engine.dialect.name == 'sqlite':
        @event.listens_for(engine, 'connect')
        def foreign_keys(connection, _):
            connection.execute('PRAGMA foreign_keys=ON')
    return engine


def get_db(request: Request):
    with Session(request.app.state.engine, expire_on_commit=False) as db:
        yield db


DB = Annotated[Session, Depends(get_db)]


def now(db: Session) -> datetime:
    if db.get_bind().dialect.name == 'postgresql':
        return db.scalar(select(func.clock_timestamp()))
    return datetime.now(UTC)


def lock(db: Session, key: int) -> None:
    if db.get_bind().dialect.name == 'postgresql':
        db.execute(select(func.pg_advisory_xact_lock(key)))
