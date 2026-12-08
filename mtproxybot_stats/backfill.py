"""Scan the chat with MTProxybot backwards and import stats of every configured proxy.

Scanned ids form one contiguous range ``[low, high]`` kept in app_state:
- on each start, messages newer than ``high`` are scanned first;
- then, until the start of the chat is reached, scanning continues below ``low``.
Running again therefore never rescans and never skips messages.
"""

from __future__ import annotations

import logging

from pyrogram import Client
from pyrogram.types import Message
from sqlalchemy.ext.asyncio import async_sessionmaker

from mtproxybot_stats.config import Settings
from mtproxybot_stats.merge import get_state, merge_parsed_into_db, set_state
from mtproxybot_stats.parse_stats import message_timestamp_utc, parse_stats_message

log = logging.getLogger(__name__)

LOW_KEY = "backfill_low_id"
HIGH_KEY = "backfill_high_id"
DONE_KEY = "backfill_reached_start"
SAVE_EVERY = 100


async def _import_message(
    m: Message, session_factory: async_sessionmaker, settings: Settings
) -> bool:
    if not m.text or "Stats for proxy" not in m.text:
        return False
    parsed = parse_stats_message(m.text, message_timestamp_utc(m))
    if not parsed:
        log.warning("Could not parse stats message id=%s", m.id)
        return False
    if settings.proxy_for(parsed.proxy_tag, parsed.endpoint) is None:
        log.debug("Skipping stats of proxy %s (not in env)", parsed.proxy_tag)
        return False
    async with session_factory() as session:
        await merge_parsed_into_db(session, parsed, m)
    return True


async def run_backfill(
    client: Client,
    session_factory: async_sessionmaker,
    settings: Settings,
) -> None:
    bot = settings.mtproxy_bot
    async with session_factory() as session:
        low_raw = await get_state(session, LOW_KEY)
        high_raw = await get_state(session, HIGH_KEY)
        done = await get_state(session, DONE_KEY) == "1"
    low = int(low_raw) if low_raw else None
    high = int(high_raw) if high_raw else None
    imported = 0

    # 1) Messages newer than the scanned range (all of history on the first run).
    #    `high` is saved only once this pass ends, so an interrupted pass is redone.
    newest: int | None = None
    scanned = 0
    async for m in client.get_chat_history(bot, min_id=(high + 1) if high else 0):
        if newest is None:
            newest = m.id
        imported += await _import_message(m, session_factory, settings)
        if high is None:
            # First run: this pass is the old-history pass, save progress as we go.
            low = m.id
            scanned += 1
            if scanned % SAVE_EVERY == 0:
                async with session_factory() as session:
                    await set_state(session, HIGH_KEY, str(newest))
                    await set_state(session, LOW_KEY, str(low))
            if scanned >= settings.backfill_max_messages:
                break
    else:
        if high is None:
            done = True

    async with session_factory() as session:
        if newest is not None:
            await set_state(session, HIGH_KEY, str(newest))
        if low is not None:
            await set_state(session, LOW_KEY, str(low))
        await set_state(session, DONE_KEY, "1" if done else "0")

    # 2) Older history below the range, if the start of the chat was not reached yet.
    if high is not None and not done and low is not None:
        scanned = 0
        async for m in client.get_chat_history(bot, max_id=low - 1):
            imported += await _import_message(m, session_factory, settings)
            low = m.id
            scanned += 1
            if scanned % SAVE_EVERY == 0:
                async with session_factory() as session:
                    await set_state(session, LOW_KEY, str(low))
            if scanned >= settings.backfill_max_messages:
                break
        else:
            done = True
        async with session_factory() as session:
            await set_state(session, LOW_KEY, str(low))
            await set_state(session, DONE_KEY, "1" if done else "0")

    log.info(
        "History scan: imported %s stats messages; scanned ids %s..%s; %s",
        imported,
        low,
        newest or high,
        "reached start of chat" if done else "older history remains",
    )
