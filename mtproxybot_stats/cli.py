from __future__ import annotations

import asyncio
import logging
import sys
from datetime import datetime, timedelta, timezone

import uvicorn
from pyrogram import Client
from pyrogram.errors import Unauthorized
from sqlalchemy.ext.asyncio import async_sessionmaker

from mtproxybot_stats.api import create_app
from mtproxybot_stats.auth import WebLogin, remove_session_files, start_client
from mtproxybot_stats.backfill import run_backfill
from mtproxybot_stats.config import Settings
from mtproxybot_stats.db import init_db, make_engine, make_session_factory
from mtproxybot_stats.fetch import fetch_live_stats, list_proxies
from mtproxybot_stats.merge import merge_parsed_into_db
from mtproxybot_stats.parse_stats import message_timestamp_utc, parse_stats_message

log = logging.getLogger(__name__)


async def _sleep_until_next_hour_utc() -> None:
    now = datetime.now(timezone.utc)
    next_hour = now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    delay = max(0.0, (next_hour - now).total_seconds())
    log.info("Sleeping %.0f s until next UTC hour", delay)
    await asyncio.sleep(delay)


async def _collect_all(
    client: Client, session_factory: async_sessionmaker, settings: Settings
) -> None:
    """Fetch live stats for every proxy in env. Raises only if all of them failed."""
    proxies = settings.proxies or await list_proxies(client, settings)
    failures = 0
    for proxy in proxies:
        try:
            msg = await fetch_live_stats(client, settings, proxy)
        except Unauthorized:
            raise
        except Exception:
            log.exception("Fetching stats for %r failed", proxy.label)
            failures += 1
            continue
        parsed = parse_stats_message(msg.text, message_timestamp_utc(msg))
        if parsed:
            async with session_factory() as session:
                await merge_parsed_into_db(session, parsed, msg)
        else:
            log.warning("Could not parse stats message id=%s", msg.id)
    if failures == len(proxies):
        raise RuntimeError("Fetching stats failed for every proxy")


async def collector_loop(
    settings: Settings, session_factory: async_sessionmaker, login: WebLogin
) -> None:
    client: Client | None = None
    backfill_done = False

    while True:
        try:
            if client is None:
                client = await start_client(settings, login)
            if not backfill_done:
                await run_backfill(client, session_factory, settings)
                backfill_done = True

            await _collect_all(client, session_factory, settings)
            await _sleep_until_next_hour_utc()

        except asyncio.CancelledError:
            raise
        except Unauthorized as e:
            # Session revoked/expired: drop it and show the QR code on /login again
            log.error("Telegram rejected the session (%s): deleting it, log in again", e.ID)
            if client is not None:
                try:
                    await client.stop()
                except Exception:
                    pass
                client = None
            remove_session_files(settings)
            login.error = f"Session was rejected by Telegram ({e.ID}). Log in again."
            backfill_done = False
            await asyncio.sleep(2)
        except Exception:
            log.exception("Run loop error; will reconnect after pause")
            if client is not None:
                try:
                    await client.stop()
                except Exception:
                    pass
                client = None
            await asyncio.sleep(20)


async def run() -> None:
    settings = Settings.from_env()
    engine = make_engine(settings.database_url)
    await init_db(engine)
    session_factory = make_session_factory(engine)
    log.info(
        "Proxies: %s",
        ", ".join(p.label for p in settings.proxies) or "all from /myproxies",
    )

    login = WebLogin()
    tasks = [collector_loop(settings, session_factory, login)]
    if settings.api_token:
        app = create_app(session_factory, settings.api_token, login)
        server = uvicorn.Server(
            uvicorn.Config(
                app, host=settings.api_host, port=settings.api_port, log_level="info"
            )
        )
        tasks.append(server.serve())
    else:
        log.warning("API_TOKEN is not set: HTTP API is disabled")

    await asyncio.gather(*tasks)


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
