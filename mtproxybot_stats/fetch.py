from __future__ import annotations

import asyncio
import logging

from pyrogram import Client
from pyrogram.types import Message

from mtproxybot_stats.config import ProxySpec, Settings
from mtproxybot_stats.parse_stats import parse_stats_message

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


def _button_texts(message: Message) -> list[str]:
    rm = message.reply_markup
    if not rm or not getattr(rm, "inline_keyboard", None):
        return []
    return [btn.text for row in rm.inline_keyboard for btn in row]


def _is_proxy_button(text: str) -> bool:
    spec = ProxySpec.from_label(text)
    return bool(spec.tag or (spec.host and "." in spec.host))


def _find_button(message: Message, proxy: ProxySpec) -> str:
    texts = [t for t in _button_texts(message) if _is_proxy_button(t)]
    found = [t for t in texts if proxy.matches_button(t)]
    if len(found) == 1:
        return found[0]
    what = "No" if not found else "More than one"
    raise ValueError(
        f"{what} /myproxies button matches {proxy.label!r}; buttons: {texts}"
    )


def _is_stats_of(m: Message | None, proxy: ProxySpec) -> bool:
    if not m or not m.text or "Stats for proxy" not in m.text:
        return False
    parsed = parse_stats_message(m.text)
    return bool(parsed and proxy.matches(parsed.proxy_tag, parsed.endpoint))


def _now() -> float:
    return asyncio.get_running_loop().time()


async def _wait_new_reply_keyboard_message(
    client: Client,
    settings: Settings,
    after_message_id: int,
    timeout: float = 120,
) -> Message:
    bot = settings.mtproxy_bot
    deadline = _now() + timeout
    while _now() < deadline:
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
    deadline = _now() + timeout
    while _now() < deadline:
        m = await client.get_messages(bot, message_ids=message_id)
        if m and _markup_has_button_text(m, "Stats"):
            return m
        await asyncio.sleep(0.65)
    raise TimeoutError("Proxy detail view with Stats did not show up")


async def _wait_stats_payload(
    client: Client,
    settings: Settings,
    proxy: ProxySpec,
    detail_message_id: int,
    timeout: float = 180,
) -> Message:
    bot = settings.mtproxy_bot
    deadline = _now() + timeout
    while _now() < deadline:
        m = await client.get_messages(bot, message_ids=detail_message_id)
        if _is_stats_of(m, proxy):
            return m

        async for m in client.get_chat_history(bot, limit=30):
            if m.id <= detail_message_id:
                break
            if _is_stats_of(m, proxy):
                return m

        await asyncio.sleep(0.85)

    raise TimeoutError(f"Stats text for {proxy.label!r} not received from MTProxybot")


async def fetch_live_stats(
    client: Client, settings: Settings, proxy: ProxySpec
) -> Message:
    bot = settings.mtproxy_bot
    log.info("Sending /myproxies to @%s", bot)
    sent = await client.send_message(bot, "/myproxies")

    proxies_view = await _wait_new_reply_keyboard_message(client, settings, sent.id)
    button = _find_button(proxies_view, proxy)
    log.info("Choosing proxy button %r", button)
    await proxies_view.click(button)

    detail = await _wait_until_stats_button(client, settings, proxies_view.id)
    log.info("Opening Stats")
    await detail.click("Stats")

    stats_msg = await _wait_stats_payload(client, settings, proxy, detail.id)
    log.info("Got stats message id=%s for %r", stats_msg.id, proxy.label)
    return stats_msg


async def list_proxies(client: Client, settings: Settings) -> tuple[ProxySpec, ...]:
    """All proxies of the account, as buttons of /myproxies."""
    sent = await client.send_message(settings.mtproxy_bot, "/myproxies")
    view = await _wait_new_reply_keyboard_message(client, settings, sent.id)
    labels = [t for t in _button_texts(view) if _is_proxy_button(t)]
    log.info("Proxies in /myproxies: %s", labels)
    return tuple(ProxySpec.from_label(t) for t in labels)
