"""HTTP API over the collected stats. Every /api route needs ``Authorization: Bearer <API_TOKEN>``."""

from __future__ import annotations

import secrets
from datetime import date, datetime

from fastapi import Depends, FastAPI, HTTPException, Query, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from mtproxybot_stats.db import CountryStatRow, DailyStatRow, HourlyStatRow, ProxyRow

_bearer = HTTPBearer(auto_error=False)


def create_app(session_factory: async_sessionmaker, api_token: str) -> FastAPI:
    def require_token(
        creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    ) -> None:
        if creds is None or not secrets.compare_digest(
            creds.credentials.encode(), api_token.encode()
        ):
            raise HTTPException(
                status.HTTP_401_UNAUTHORIZED,
                "Invalid or missing token",
                headers={"WWW-Authenticate": "Bearer"},
            )

    app = FastAPI(title="MTProxy stats", version="0.1.0")
    auth = [Depends(require_token)]

    @app.get("/health")
    async def health() -> dict:
        return {"ok": True}

    @app.get("/api/proxies", dependencies=auth)
    async def proxies() -> list[dict]:
        """Known proxies with their latest day."""
        async with session_factory() as s:
            tags = (
                await s.execute(
                    select(DailyStatRow.proxy_tag, func.max(DailyStatRow.day_utc))
                    .group_by(DailyStatRow.proxy_tag)
                )
            ).all()
            endpoints = dict(
                (await s.execute(select(ProxyRow.proxy_tag, ProxyRow.endpoint))).all()
            )
        return [
            {"proxy_tag": tag, "endpoint": endpoints.get(tag), "last_day_utc": last}
            for tag, last in tags
        ]

    @app.get("/api/daily", dependencies=auth)
    async def daily(
        proxy_tag: str | None = None,
        date_from: date | None = Query(None, alias="from"),
        date_to: date | None = Query(None, alias="to"),
    ) -> list[dict]:
        q = select(DailyStatRow).order_by(DailyStatRow.proxy_tag, DailyStatRow.day_utc)
        if proxy_tag:
            q = q.where(DailyStatRow.proxy_tag == proxy_tag)
        if date_from:
            q = q.where(DailyStatRow.day_utc >= date_from)
        if date_to:
            q = q.where(DailyStatRow.day_utc <= date_to)
        async with session_factory() as s:
            rows = (await s.execute(q)).scalars().all()
        return [
            {
                "proxy_tag": r.proxy_tag,
                "day_utc": r.day_utc,
                "connections": r.connections,
                "as_of": r.source_edit_at,
            }
            for r in rows
        ]

    @app.get("/api/hourly", dependencies=auth)
    async def hourly(
        proxy_tag: str | None = None,
        date_from: date | None = Query(None, alias="from"),
        date_to: date | None = Query(None, alias="to"),
    ) -> list[dict]:
        q = select(HourlyStatRow).order_by(
            HourlyStatRow.proxy_tag, HourlyStatRow.day_utc, HourlyStatRow.slot_label
        )
        if proxy_tag:
            q = q.where(HourlyStatRow.proxy_tag == proxy_tag)
        if date_from:
            q = q.where(HourlyStatRow.day_utc >= date_from)
        if date_to:
            q = q.where(HourlyStatRow.day_utc <= date_to)
        async with session_factory() as s:
            rows = (await s.execute(q)).scalars().all()
        return [
            {
                "proxy_tag": r.proxy_tag,
                "day_utc": r.day_utc,
                "slot": r.slot_label,
                "connections": r.connections,
                "as_of": r.source_edit_at,
            }
            for r in rows
        ]

    @app.get("/api/countries", dependencies=auth)
    async def countries(
        proxy_tag: str | None = None,
        at: datetime | None = Query(
            None, description="Snapshot at or before this time; latest if omitted"
        ),
    ) -> list[dict]:
        """Top countries over the last week, one snapshot per proxy."""
        snap = select(
            CountryStatRow.proxy_tag,
            func.max(CountryStatRow.as_of_edit_at).label("as_of"),
        ).group_by(CountryStatRow.proxy_tag)
        if proxy_tag:
            snap = snap.where(CountryStatRow.proxy_tag == proxy_tag)
        if at:
            snap = snap.where(CountryStatRow.as_of_edit_at <= at)
        snap = snap.subquery()
        q = (
            select(CountryStatRow)
            .join(
                snap,
                (CountryStatRow.proxy_tag == snap.c.proxy_tag)
                & (CountryStatRow.as_of_edit_at == snap.c.as_of),
            )
            .order_by(CountryStatRow.proxy_tag, CountryStatRow.rank)
        )
        async with session_factory() as s:
            rows = (await s.execute(q)).scalars().all()
        return [
            {
                "proxy_tag": r.proxy_tag,
                "as_of": r.as_of_edit_at,
                "rank": r.rank,
                "country": r.country_code,
                "connections": r.connections,
                "percent": r.percent,
            }
            for r in rows
        ]

    return app
