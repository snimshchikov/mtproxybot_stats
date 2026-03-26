from __future__ import annotations

import asyncio
import logging
import sys
from datetime import datetime, timedelta, timezone

from pyrogram import Client

from mtproxybot_stats.auth import start_client
from mtproxybot_stats.backfill import run_backfill
from mtproxybot_stats.config import Settings
from mtproxybot_stats.db import init_db, make_engine, make_session_factory
from mtproxybot_stats.fetch import fetch_live_stats
from mtproxybot_stats.merge import merge_parsed_into_db
from mtproxybot_stats.parse_stats import parse_stats_message

log = logging.getLogger(__name__)


async def _sleep_until_next_hour_utc() -> None:
    now = datetime.now(timezone.utc)
    next_hour = now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    delay = max(0.0, (next_hour - now).total_seconds())
    log.info("Sleeping %.0f s until next UTC hour", delay)
    await asyncio.sleep(delay)


async def run() -> None:
    settings = Settings.from_env()
    engine = make_engine(settings.database_url)
    await init_db(engine)
    session_factory = make_session_factory(engine)

    client: Client | None = None
    backfill_done = False

    while True:
        try:
            if client is None:
                client = await start_client(settings)
                if not backfill_done:
                    await run_backfill(client, session_factory, settings)
                    backfill_done = True

            stats_msg = await fetch_live_stats(client, settings)
            parsed = parse_stats_message(stats_msg.text)
            if parsed:
                async with session_factory() as session:
                    await merge_parsed_into_db(session, parsed, stats_msg)
            else:
                log.warning("Could not parse stats message id=%s", stats_msg.id)

            await _sleep_until_next_hour_utc()

        except asyncio.CancelledError:
            raise
        except KeyboardInterrupt:
            raise
        except Exception:
            log.exception("Run loop error; will reconnect after pause")
            if client is not None:
                try:
                    await client.stop()
                except Exception:
                    pass
                client = None
            await asyncio.sleep(20)


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    try:
        asyncio.run(run())
    except KeyError as e:
        log.error("Missing required environment variable: %s", e)
        sys.exit(1)
    except KeyboardInterrupt:
        log.info("Stopped")


if __name__ == "__main__":
    main()
