from __future__ import annotations

from dataclasses import dataclass
import os

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True, slots=True)
class Settings:
    api_id: int
    api_hash: str
    session_name: str
    telegram_2fa_password: str | None
    database_url: str
    mtproxy_bot: str
    proxy_button_label: str
    stats_match_token: str
    backfill_max_batches: int
    qr_image_path: str

    @staticmethod
    def from_env() -> Settings:
        api_id_raw = os.environ["TELEGRAM_API_ID"]
        api_id = int(api_id_raw)
        api_hash = os.environ["TELEGRAM_API_HASH"]
        label = os.environ["MTPROXY_PROXY_LABEL"].strip()
        token = os.environ.get("MTPROXY_STATS_TOKEN", "").strip()
        if not token:
            token = label.split()[-1] if label.split() else label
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
            proxy_button_label=label,
            stats_match_token=token,
            backfill_max_batches=int(os.environ.get("BACKFILL_MAX_BATCHES", "200")),
            qr_image_path=os.environ.get("TELEGRAM_QR_IMAGE_PATH", "login_qr.png"),
        )
