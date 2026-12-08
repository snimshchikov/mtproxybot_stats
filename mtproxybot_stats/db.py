from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Date, DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.ext.asyncio import AsyncAttrs, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase, AsyncAttrs):
    pass


class ProxyRow(Base):
    __tablename__ = "proxy"

    proxy_tag: Mapped[str] = mapped_column(String(256), primary_key=True)
    endpoint: Mapped[str] = mapped_column(String(256))


class DailyStatRow(Base):
    __tablename__ = "daily_stat"
    __table_args__ = (
        UniqueConstraint("proxy_tag", "day_utc", name="uq_daily_proxy_day"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    proxy_tag: Mapped[str] = mapped_column(String(256), index=True)
    day_utc: Mapped[date] = mapped_column(Date, index=True)
    connections: Mapped[int] = mapped_column(Integer)
    source_message_id: Mapped[int] = mapped_column(Integer)
    source_edit_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class HourlyStatRow(Base):
    __tablename__ = "hourly_stat"
    __table_args__ = (
        UniqueConstraint(
            "proxy_tag", "day_utc", "slot_label", name="uq_hourly_proxy_day_slot"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    proxy_tag: Mapped[str] = mapped_column(String(256), index=True)
    day_utc: Mapped[date] = mapped_column(Date, index=True)
    slot_label: Mapped[str] = mapped_column(String(32))
    connections: Mapped[int] = mapped_column(Integer)
    source_message_id: Mapped[int] = mapped_column(Integer)
    source_edit_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CountryStatRow(Base):
    __tablename__ = "country_stat"
    __table_args__ = (
        UniqueConstraint(
            "proxy_tag",
            "as_of_edit_at",
            "rank",
            name="uq_country_proxy_snapshot_rank",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    proxy_tag: Mapped[str] = mapped_column(String(256), index=True)
    as_of_edit_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    rank: Mapped[int] = mapped_column(Integer)
    country_code: Mapped[str] = mapped_column(String(8))
    connections: Mapped[int] = mapped_column(Integer)
    percent: Mapped[int] = mapped_column(Integer)
    source_message_id: Mapped[int] = mapped_column(Integer)


class AppStateRow(Base):
    __tablename__ = "app_state"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text)


def make_engine(database_url: str):
    return create_async_engine(database_url, echo=False)


def make_session_factory(engine):
    return async_sessionmaker(engine, expire_on_commit=False)


async def init_db(engine) -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
