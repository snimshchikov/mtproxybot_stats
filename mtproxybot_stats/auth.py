"""Telegram login driven from the web page (/login), not from the console.

The collector calls :func:`start_client`. If the session is not authorized it waits
while :class:`WebLogin` exposes the QR code and accepts the 2FA password from the API.
The password is used once and never stored.
"""

from __future__ import annotations

import asyncio
import io
import logging
import sys
from pathlib import Path

import qrcode
import qrcode.image.svg
from pyrogram import Client, raw
from pyrogram.errors import AuthTokenExpired, BadRequest, SessionPasswordNeeded
from pyrogram.qrlogin import QRLogin

from mtproxybot_stats.config import Settings

log = logging.getLogger(__name__)


class WebLogin:
    """Login state shared between the collector and the API."""

    def __init__(self) -> None:
        self.state = "starting"  # starting | qr | password | authorized
        self.qr_url: str | None = None
        self.password_hint: str | None = None
        self.user: str | None = None
        self.error: str | None = None
        self._passwords: asyncio.Queue[tuple[str, asyncio.Future[str | None]]] = (
            asyncio.Queue()
        )

    def status(self) -> dict:
        return {
            "state": self.state,
            "qr_svg": _qr_svg(self.qr_url) if self.state == "qr" and self.qr_url else None,
            "password_hint": self.password_hint if self.state == "password" else None,
            "user": self.user,
            "error": self.error,
        }

    async def submit_password(self, password: str) -> str | None:
        """Hand the password to the login loop; returns an error text or None on success."""
        if self.state != "password":
            return f"Password is not expected now (state: {self.state})"
        fut: asyncio.Future[str | None] = asyncio.get_running_loop().create_future()
        await self._passwords.put((password, fut))
        return await fut

    async def _qr_flow(self, client: Client) -> None:
        qr_login = QRLogin(client, [])
        await qr_login.recreate()
        while True:
            self.state, self.qr_url = "qr", qr_login.url
            log.info("Not logged in: open /login on the API and scan the QR code")
            if sys.stdout.isatty():
                q = qrcode.QRCode()
                q.add_data(qr_login.url)
                q.print_ascii(tty=True)
            try:
                if await qr_login.wait():
                    return
            except (asyncio.TimeoutError, AuthTokenExpired):
                await qr_login.recreate()
            except SessionPasswordNeeded:
                await self._password_flow(client)
                return

    async def _password_flow(self, client: Client) -> None:
        self.qr_url = None
        self.password_hint = await client.get_password_hint()
        self.state = "password"
        log.info("2FA password needed: enter it on /login")
        while True:
            password, fut = await self._passwords.get()
            try:
                await client.check_password(password)
            except BadRequest as e:
                self.error = e.MESSAGE
                fut.set_result(e.MESSAGE)
                continue
            finally:
                del password
            self.error = None
            fut.set_result(None)
            return


def _qr_svg(data: str) -> str:
    img = qrcode.make(data, image_factory=qrcode.image.svg.SvgPathImage, box_size=12)
    buf = io.BytesIO()
    img.save(buf)
    svg = buf.getvalue().decode()
    return svg[svg.find("<svg"):]


def _remove_session_sqlite(settings: Settings) -> None:
    for suffix in (".session", ".session-journal"):
        path: Path = settings.workdir / f"{settings.session_name}{suffix}"
        if path.is_file():
            path.unlink()
            log.warning("Removed session file: %s", path)


async def start_client(settings: Settings, login: WebLogin) -> Client:
    """Same steps as ``Client.start()``, but login goes through :class:`WebLogin`."""
    if settings.reset_session:
        log.warning("TELEGRAM_RESET_SESSION is set: deleting existing session files")
        _remove_session_sqlite(settings)

    settings.workdir.mkdir(parents=True, exist_ok=True)
    client = Client(
        settings.session_name,
        api_id=settings.api_id,
        api_hash=settings.api_hash,
        ipv6=settings.ipv6,
        workdir=settings.workdir,
    )

    login.state = "starting"
    try:
        authorized = await client.connect()
        if not authorized:
            if not settings.api_token:
                log.error("Not logged in and API_TOKEN is empty: set it to log in at /login")
            await login._qr_flow(client)
        await client.invoke(raw.functions.updates.GetState())
    except BaseException:
        login.state = "starting"
        if client.is_connected:
            await client.disconnect()
        raise

    client.me = await client.get_me()
    await client.initialize()
    login.state = "authorized"
    login.qr_url = login.password_hint = login.error = None
    login.user = client.me.username or str(client.me.id)
    log.info("Logged in as %s", login.user)

    await client.send_message(
        "me", "MTProxy stats userbot session is active (kurigram/pyrogram)."
    )
    return client
