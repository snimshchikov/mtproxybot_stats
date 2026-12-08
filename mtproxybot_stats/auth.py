from __future__ import annotations

import logging
from pathlib import Path

from pyrogram import Client

from mtproxybot_stats.config import Settings

log = logging.getLogger(__name__)


def _remove_session_sqlite(settings: Settings) -> None:
    for suffix in (".session", ".session-journal"):
        path: Path = settings.workdir / f"{settings.session_name}{suffix}"
        if path.is_file():
            path.unlink()
            log.warning("Removed session file: %s", path)


async def start_client(settings: Settings) -> Client:
    """
    Kurigram user auth: https://docs.kurigram.icu/start/auth/
    Async equivalent of ``app.run(use_qr=True)`` — QR is printed in the console by Pyrogram.
    """
    print("got here")
    if settings.reset_session:
        log.warning("TELEGRAM_RESET_SESSION is set: deleting existing session files")
        _remove_session_sqlite(settings)

    client = Client(
        settings.session_name,
        api_id=settings.api_id,
        api_hash=settings.api_hash,
        password=settings.telegram_2fa_password or None,
        ipv6=settings.ipv6,
        workdir=settings.workdir,
    )

    try:
        await client.start(use_qr=True)
        print("client started")
    except Exception:
        log.exception(
            "Telegram start(use_qr=True) failed. If you see Auth/KeyError errors, set "
            "TELEGRAM_RESET_SESSION=1 once (or delete %s.session* in %s) and try again. "
            "You can also try TELEGRAM_IPV6=1 if IPv4 to Telegram is blocked.",
            settings.session_name,
            settings.workdir,
        )
        raise

    await client.send_message(
        "me",
        "MTProxy stats userbot session is active (kurigram/pyrogram).",
    )
    return client
