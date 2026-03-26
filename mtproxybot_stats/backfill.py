from __future__ import annotations

import logging

from pyrogram import Client
from pyrogram.methods.messages.get_chat_history import get_chunk
from sqlalchemy.ext.asyncio import async_sessionmaker

from mtproxybot_stats.config import Settings
from mtproxybot_stats.merge import get_state, merge_parsed_into_db, set_state
from mtproxybot_stats.parse_stats import parse_stats_message

log = logging.getLogger(__name__)

BACKFILL_OFFSET_KEY = "mtproxy_backfill_next_offset_id"


async def run_backfill(
    client: Client,
    session_factory: async_sessionmaker,
    settings: Settings,
) -> None:
    async with session_factory() as session:
        prev = await get_state(session, BACKFILL_OFFSET_KEY)
    offset_id = int(prev) if prev else 0
    log.info("History import starting (next_offset_id=%s)", offset_id)

    for batch in range(settings.backfill_max_batches):
        chunk = await get_chunk(
            client,
            settings.mtproxy_bot,
            limit=100,
            offset=0,
            offset_id=offset_id,
            reverse=False,
        )
        if not chunk:
            log.info("Backfill finished: no more messages (offset %s)", offset_id)
            break

        for m in chunk:
            if not m.text or settings.stats_match_token not in m.text:
                continue
            parsed = parse_stats_message(m.text)
            if not parsed:
                continue
            async with session_factory() as session:
                await merge_parsed_into_db(session, parsed, m)

        offset_id = chunk[-1].id
        async with session_factory() as session:
            await set_state(session, BACKFILL_OFFSET_KEY, str(offset_id))

        log.info(
            "Backfill batch %s stored (next_offset_id=%s)",
            batch + 1,
            offset_id,
        )
