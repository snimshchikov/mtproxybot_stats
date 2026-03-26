from __future__ import annotations

import asyncio
import logging

from pyrogram import Client, raw
from pyrogram.errors import AuthTokenExpired, SessionPasswordNeeded

from mtproxybot_stats.config import Settings

log = logging.getLogger(__name__)


async def authorize_qr_file_and_terminal(client: Client, settings: Settings):
    from pyrogram.qrlogin import QRLogin
    from qrcode import QRCode

    qr_login = QRLogin(client, [])
    await qr_login.recreate()

    while True:
        try:
            qr = QRCode(version=1)
            qr.add_data(qr_login.url)
            img = qr.make_image(fill_color="black", back_color="white")
            img.save(settings.qr_image_path)
            print(
                f"QR saved to {settings.qr_image_path}\n"
                f"Login link: {qr_login.url}\n"
                "Scan in Telegram: Settings → Devices → Link Desktop Device.\n",
                flush=True,
            )
            qr.print_ascii(tty=True)

            signed_in = await qr_login.wait()
            if signed_in:
                log.info("Signed in as %s", signed_in.id)
                return
        except asyncio.TimeoutError:
            log.info("QR token timeout, refreshing")
            await qr_login.recreate()
        except AuthTokenExpired:
            log.info("QR token expired, refreshing")
            await qr_login.recreate()
        except SessionPasswordNeeded:
            pwd = settings.telegram_2fa_password
            if not pwd:
                raise RuntimeError(
                    "Two-step verification enabled. Set TELEGRAM_PASSWORD in the environment."
                ) from None
            await client.check_password(pwd)
            return


async def start_client(settings: Settings) -> Client:
    client = Client(
        settings.session_name,
        api_id=settings.api_id,
        api_hash=settings.api_hash,
        password=settings.telegram_2fa_password or None,
    )
    client.load_plugins()
    authorized = await client.connect()

    try:
        if not authorized:
            await authorize_qr_file_and_terminal(client, settings)

        await client.invoke(raw.functions.updates.GetState())
    except (Exception, KeyboardInterrupt):
        await client.disconnect()
        raise

    client.me = await client.get_me()
    await client.initialize()
    await client.send_message(
        "me",
        "MTProxy stats userbot session is active (kurigram/pyrogram).",
    )
    return client
