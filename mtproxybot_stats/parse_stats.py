from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timezone


@dataclass(frozen=True, slots=True)
class ParsedStats:
    proxy_tag: str
    endpoint: str
    daily: dict[date, int]
    hourly: dict[str, int]
    hourly_day_utc: date
    countries: list[tuple[int, str, int, int]]
    raw_footer: str | None


def _norm_int(s: str) -> int:
    return int(re.sub(r"\D+", "", s))


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def parse_stats_message(text: str | None) -> ParsedStats | None:
    if not text or "Stats for proxy" not in text or "Daily stats:" not in text:
        return None

    lines = text.splitlines()
    tag_m = re.search(r"Stats for proxy with tag\s+(.+)", lines[0].strip())
    if not tag_m:
        return None
    proxy_tag = tag_m.group(1).strip()

    endpoint = ""
    idx = 1
    while idx < len(lines):
        line = lines[idx].strip()
        idx += 1
        if not line:
            continue
        if line.startswith("Daily stats:"):
            idx -= 1
            break
        endpoint = line
        break

    daily: dict[date, int] = {}
    hourly: dict[str, int] = {}
    countries: list[tuple[int, str, int, int]] = []
    hourly_day: date | None = None
    section: str | None = None
    raw_footer: str | None = None
    footer_markers = (
        "All times are in UTC.",
        "Created just now",
        "expires in",
    )

    daily_line_re = re.compile(r"^(\d{4}-\d{2}-\d{2})\s+(.+)$")
    hourly_line_re = re.compile(r"^(\d{2}:\d{2}-\d{2}:\d{2})\s+(.+)$")
    country_line_re = re.compile(
        r"^\s*(\d+)\.\s+.+?([A-Z]{2})\s+([\d\s\u00a0\u202f]+)\s+(\d+)\s*%\s*$"
    )

    for line in lines[idx:]:
        s = line.strip()
        if any(m in line for m in footer_markers):
            raw_footer = line.strip()
            continue
        if s == "Daily stats:":
            section = "daily"
            continue
        if s == "Hourly stats:":
            section = "hourly"
            continue
        if "Users last week" in s or s.startswith("Users last week"):
            section = "countries"
            continue
        if not s:
            continue

        if section == "daily":
            m = daily_line_re.match(line.strip())
            if m:
                d = date.fromisoformat(m.group(1))
                daily[d] = _norm_int(m.group(2))
                if hourly_day is None:
                    hourly_day = d

        elif section == "hourly":
            m = hourly_line_re.match(line.strip())
            if m:
                hourly[m.group(1)] = _norm_int(m.group(2))

        elif section == "countries":
            m = country_line_re.match(line)
            if m:
                countries.append(
                    (
                        int(m.group(1)),
                        m.group(2),
                        _norm_int(m.group(3)),
                        int(m.group(4)),
                    )
                )

    if hourly_day is None:
        return None

    return ParsedStats(
        proxy_tag=proxy_tag,
        endpoint=endpoint,
        daily=daily,
        hourly=hourly,
        hourly_day_utc=hourly_day,
        countries=countries,
        raw_footer=raw_footer,
    )


def message_timestamp_utc(message) -> datetime:
    if message.edit_date:
        return _ensure_utc(message.edit_date)
    if message.date:
        return _ensure_utc(message.date)
    return datetime.now(timezone.utc)
