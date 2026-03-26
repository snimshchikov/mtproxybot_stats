from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from mtproxybot_stats.db import AppStateRow, CountryStatRow, DailyStatRow, HourlyStatRow
from mtproxybot_stats.parse_stats import ParsedStats, message_timestamp_utc


async def merge_parsed_into_db(
    session: AsyncSession, parsed: ParsedStats, message
) -> None:
    ts = message_timestamp_utc(message)
    msg_id = int(message.id)

    for day, val in parsed.daily.items():
        stmt = (
            sqlite_insert(DailyStatRow)
            .values(
                proxy_tag=parsed.proxy_tag,
                day_utc=day,
                connections=int(val),
                source_message_id=msg_id,
                source_edit_at=ts,
            )
            .on_conflict_do_nothing(index_elements=["proxy_tag", "day_utc"])
        )
        await session.execute(stmt)

    for slot, val in parsed.hourly.items():
        stmt = (
            sqlite_insert(HourlyStatRow)
            .values(
                proxy_tag=parsed.proxy_tag,
                day_utc=parsed.hourly_day_utc,
                slot_label=slot,
                connections=int(val),
                source_message_id=msg_id,
                source_edit_at=ts,
            )
            .on_conflict_do_nothing(
                index_elements=["proxy_tag", "day_utc", "slot_label"]
            )
        )
        await session.execute(stmt)

    for rank, code, count, pct in parsed.countries:
        stmt = (
            sqlite_insert(CountryStatRow)
            .values(
                proxy_tag=parsed.proxy_tag,
                as_of_edit_at=ts,
                rank=int(rank),
                country_code=code,
                connections=int(count),
                percent=int(pct),
                source_message_id=msg_id,
            )
            .on_conflict_do_nothing(
                index_elements=["proxy_tag", "as_of_edit_at", "rank"]
            )
        )
        await session.execute(stmt)

    await session.commit()


async def get_state(session: AsyncSession, key: str) -> str | None:
    r = await session.execute(select(AppStateRow.value).where(AppStateRow.key == key))
    row = r.one_or_none()
    return row[0] if row else None


async def set_state(session: AsyncSession, key: str, value: str) -> None:
    stmt = (
        sqlite_insert(AppStateRow)
        .values(key=key, value=value)
        .on_conflict_do_update(index_elements=["key"], set_={"value": value})
    )
    await session.execute(stmt)
    await session.commit()
