from __future__ import annotations

import asyncio
import logging

from pyrogram import Client
from pyrogram.types import Message

from mtproxybot_stats.config import Settings

log = logging.getLogger(__name__)


def _from_mtproxy_bot(message: Message, bot_username: str) -> bool:
    u = message.from_user
    if not u or not u.is_bot:
        return False
    un = u.username
    return bool(un and un.lower() == bot_username.lower())


def _markup_has_button_text(message: Message, text: str) -> bool:
    rm = message.reply_markup
    if not rm or not rm.inline_keyboard:
        return False
    for row in rm.inline_keyboard:
        for btn in row:
            if btn.text == text:
                return True
    return False


async def _wait_new_reply_keyboard_message(
    client: Client,
    settings: Settings,
    after_message_id: int,
    timeout: float = 120,
) -> Message:
    bot = settings.mtproxy_bot
    deadline = asyncio.get_event_loop().time() + timeout
    while asyncio.get_event_loop().time() < deadline:
        async for m in client.get_chat_history(bot, limit=20):
            if m.id <= after_message_id:
                break
            if _from_mtproxy_bot(m, bot) and m.reply_markup:
                return m
        await asyncio.sleep(0.65)
    raise TimeoutError("MTProxybot did not answer /myproxies in time")


async def _wait_until_stats_button(
    client: Client, settings: Settings, message_id: int, timeout: float = 120
) -> Message:
    bot = settings.mtproxy_bot
    deadline = asyncio.get_event_loop().time() + timeout
    while asyncio.get_event_loop().time() < deadline:
        m = await client.get_messages(bot, message_ids=message_id)
        if m and _markup_has_button_text(m, "Stats"):
            return m
        await asyncio.sleep(0.65)
    raise TimeoutError("Proxy detail view with Stats did not show up")


async def _wait_stats_payload(
    client: Client,
    settings: Settings,
    detail_message_id: int,
    timeout: float = 180,
) -> Message:
    bot = settings.mtproxy_bot
    token = settings.stats_match_token
    deadline = asyncio.get_event_loop().time() + timeout
    while asyncio.get_event_loop().time() < deadline:
        m = await client.get_messages(bot, message_ids=detail_message_id)
        if (
            m
            and m.text
            and "Stats for proxy" in m.text
            and "Daily stats:" in m.text
            and token in m.text
        ):
            return m

        async for m in client.get_chat_history(bot, limit=30):
            if m.id <= detail_message_id:
                break
            if (
                m.text
                and "Stats for proxy" in m.text
                and "Daily stats:" in m.text
                and token in m.text
            ):
                return m

        await asyncio.sleep(0.85)

    raise TimeoutError("Stats text not received from MTProxybot")


async def fetch_live_stats(client: Client, settings: Settings) -> Message:
    bot = settings.mtproxy_bot
    log.info("Sending /myproxies to @%s", bot)
    sent = await client.send_message(bot, "/myproxies")

    proxies_view = await _wait_new_reply_keyboard_message(client, settings, sent.id)
    log.info("Choosing proxy button %r", settings.proxy_button_label)
    await proxies_view.click(settings.proxy_button_label)

    detail = await _wait_until_stats_button(
        client, settings, proxies_view.id
    )
    log.info("Opening Stats")
    await detail.click("Stats")

    stats_msg = await _wait_stats_payload(client, settings, detail.id)
    log.info("Got stats message id=%s", stats_msg.id)
    return stats_msg
