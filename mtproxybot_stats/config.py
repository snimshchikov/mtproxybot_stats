from __future__ import annotations

from dataclasses import dataclass
import os
import re
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


def _env_bool(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "on")


_HEX_TAG_RE = re.compile(r"^[0-9a-fA-F]{8,}$")


@dataclass(frozen=True, slots=True)
class ProxySpec:
    """One proxy from env: the exact button label shown by /myproxies.

    Label looks like ``tg-proxy.link b924f0c45696da9c129275309647f2c7``.
    """

    label: str
    host: str | None
    tag: str | None

    @staticmethod
    def from_label(label: str) -> ProxySpec:
        parts = label.split()
        tag = parts[-1].lower() if parts and _HEX_TAG_RE.match(parts[-1]) else None
        host_part = parts[0] if parts and (tag is None or len(parts) > 1) else None
        host = host_part.split(":")[0].lower() if host_part else None
        return ProxySpec(label=label, host=host, tag=tag)

    def matches(self, msg_tag: str, endpoint: str) -> bool:
        """Match a stats message (tag like ``...9647f2c7``, endpoint ``host:443``)."""
        short = msg_tag.lstrip(".").strip().lower()
        if self.tag and short:
            return self.tag.endswith(short)
        ep_host = endpoint.split(":")[0].strip().lower()
        return bool(self.host and ep_host and self.host == ep_host)


def _parse_proxies() -> tuple[ProxySpec, ...]:
    raw = os.environ.get("MTPROXY_PROXIES", "").strip()
    if not raw:
        raw = os.environ.get("MTPROXY_PROXY_LABEL", "").strip()
    labels = [p.strip() for p in re.split(r"[,;\n]", raw) if p.strip()]
    if not labels:
        raise KeyError("MTPROXY_PROXIES")
    return tuple(ProxySpec.from_label(lbl) for lbl in labels)


@dataclass(frozen=True, slots=True)
class Settings:
    api_id: int
    api_hash: str
    session_name: str
    telegram_2fa_password: str | None
    database_url: str
    mtproxy_bot: str
    proxies: tuple[ProxySpec, ...]
    backfill_max_messages: int
    workdir: Path
    ipv6: bool
    reset_session: bool
    api_token: str | None
    api_host: str
    api_port: int

    def proxy_for(self, msg_tag: str, endpoint: str) -> ProxySpec | None:
        for p in self.proxies:
            if p.matches(msg_tag, endpoint):
                return p
        return None

    @staticmethod
    def from_env() -> Settings:
        api_id = int(os.environ["TELEGRAM_API_ID"])
        api_hash = os.environ["TELEGRAM_API_HASH"]
        workdir_raw = os.environ.get("TELEGRAM_WORKDIR", "").strip()
        workdir = Path(workdir_raw) if workdir_raw else Path(sys.argv[0]).resolve().parent
        return Settings(
            api_id=api_id,
            api_hash=api_hash,
            session_name=os.environ.get("TELEGRAM_SESSION_NAME", "mtproxy_stats"),
            telegram_2fa_password=os.environ.get("TELEGRAM_PASSWORD")
            or os.environ.get("TELEGRAM_2FA_PASSWORD"),
            database_url=os.environ.get(
                "DATABASE_URL", "sqlite+aiosqlite:///./mtproxybot_stats.db"
            ),
            mtproxy_bot=os.environ.get("MTPROXY_BOT_USERNAME", "MTProxybot").lstrip("@"),
            proxies=_parse_proxies(),
            backfill_max_messages=int(os.environ.get("BACKFILL_MAX_MESSAGES", "20000")),
            workdir=workdir,
            ipv6=_env_bool("TELEGRAM_IPV6"),
            reset_session=_env_bool("TELEGRAM_RESET_SESSION"),
            api_token=os.environ.get("API_TOKEN", "").strip() or None,
            api_host=os.environ.get("API_HOST", "127.0.0.1"),
            api_port=int(os.environ.get("API_PORT", "8080")),
        )
