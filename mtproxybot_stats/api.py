"""HTTP API over the collected stats. Every /api route needs ``Authorization: Bearer <API_TOKEN>``."""

from __future__ import annotations

import secrets
from datetime import date, datetime
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Query, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from mtproxybot_stats.auth import WebLogin
from mtproxybot_stats.db import CountryStatRow, DailyStatRow, HourlyStatRow, ProxyRow

_bearer = HTTPBearer(auto_error=False)

TAG = "Proxy tag as the bot prints it, e.g. `...9647f2c7`"
AS_OF = "UTC time of the bot message this value comes from"


class Proxy(BaseModel):
    proxy_tag: str = Field(description=TAG)
    endpoint: str | None = Field(description="host:port, e.g. `tg-proxy.link:443`")
    last_day_utc: date | None = Field(description="Latest day with daily stats")


class DailyStat(BaseModel):
    proxy_tag: str = Field(description=TAG)
    day_utc: date
    connections: int = Field(
        description="Count the bot reports for the day; partial for the current day"
    )
    as_of: datetime = Field(description=AS_OF)


class HourlyStat(BaseModel):
    proxy_tag: str = Field(description=TAG)
    day_utc: date
    slot: str = Field(description="UTC hour, `HH:00-HH:59`")
    connections: int = Field(description="Partial while the hour is in progress")
    as_of: datetime = Field(description=AS_OF)


class CountryStat(BaseModel):
    proxy_tag: str = Field(description=TAG)
    as_of: datetime = Field(description="UTC time of this snapshot")
    rank: int = Field(description="1..10")
    country: str = Field(description="ISO 3166-1 alpha-2 code")
    connections: int = Field(description="Users over the 7 days before `as_of`")
    percent: int = Field(description="Share of all users, rounded")


class LoginStatus(BaseModel):
    state: str = Field(description="starting | qr | password | authorized")
    qr_svg: str | None = Field(description="QR code to scan, SVG markup (state=qr)")
    password_hint: str | None = Field(description="2FA hint (state=password)")
    user: str | None = Field(description="Logged-in account (state=authorized)")
    error: str | None = Field(description="Last login error, e.g. wrong password")


class PasswordIn(BaseModel):
    password: str


_LOGIN_PAGE = (Path(__file__).parent / "login.html").read_text(encoding="utf-8")


def create_app(
    session_factory: async_sessionmaker, api_token: str, login: WebLogin | None = None
) -> FastAPI:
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

    @app.get("/", include_in_schema=False)
    async def root() -> RedirectResponse:
        return RedirectResponse("/login")

    @app.get("/health", summary="Liveness check, no token needed")
    async def health() -> dict[str, bool]:
        return {"ok": True}

    @app.get("/auth", response_class=HTMLResponse, include_in_schema=False)
    @app.get("/login", response_class=HTMLResponse, include_in_schema=False)
    async def login_page() -> str:
        """Static page; it asks for the API token and calls /api/auth/* with it."""
        return _LOGIN_PAGE

    @app.get("/api/auth/status", dependencies=auth, tags=["login"])
    async def auth_status() -> LoginStatus:
        """Telegram login state of the userbot."""
        if login is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Login is not available")
        return LoginStatus(**login.status())

    @app.post("/api/auth/password", dependencies=auth, tags=["login"])
    async def auth_password(body: PasswordIn) -> LoginStatus:
        """Send the 2FA password (state=password). It is used once and not stored."""
        if login is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Login is not available")
        err = await login.submit_password(body.password)
        if err:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, err)
        return LoginStatus(**login.status())

    @app.get("/api/proxies", dependencies=auth)
    async def proxies() -> list[Proxy]:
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
        proxy_tag: str | None = Query(None, description=TAG),
        date_from: date | None = Query(None, alias="from"),
        date_to: date | None = Query(None, alias="to"),
    ) -> list[DailyStat]:
        """Daily counts, oldest first. `from`/`to` are inclusive UTC days."""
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
        proxy_tag: str | None = Query(None, description=TAG),
        date_from: date | None = Query(None, alias="from"),
        date_to: date | None = Query(None, alias="to"),
    ) -> list[HourlyStat]:
        """Hourly counts, oldest first. `from`/`to` are inclusive UTC days."""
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
        proxy_tag: str | None = Query(None, description=TAG),
        at: datetime | None = Query(
            None, description="Snapshot at or before this time; latest if omitted"
        ),
    ) -> list[CountryStat]:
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
