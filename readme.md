# mtproxybot_stats

Telegram userbot that collects @MTProxybot stats for your proxies into SQLite and serves them over HTTP.

On start it scans the chat with the bot backwards and imports every past stats message of the configured proxies. Then every UTC hour it runs `/myproxies → <proxy> → Stats` for each proxy.

## Environment

| Variable | Required | Meaning |
|---|---|---|
| `TELEGRAM_API_ID`, `TELEGRAM_API_HASH` | yes | from my.telegram.org |
| `MTPROXY_PROXIES` | yes | proxy button labels exactly as `/myproxies` shows them, separated by `,` `;` or newlines, e.g. `tg-proxy.link b924f0c4...9647f2c7, tele-connect.app 1a2b...6306eac1`. `MTPROXY_PROXY_LABEL` (one proxy) still works. |
| `API_TOKEN` | for the API | bearer token; without it the API is off |
| `API_HOST` / `API_PORT` | no | default `127.0.0.1` / `8080` |
| `BACKFILL_MAX_MESSAGES` | no | most history messages scanned per start (default 20000); the scan continues on the next start |
| `DATABASE_URL` | no | default `sqlite+aiosqlite:///./mtproxybot_stats.db` |
| `TELEGRAM_PASSWORD`, `TELEGRAM_WORKDIR`, `TELEGRAM_SESSION_NAME`, `TELEGRAM_IPV6`, `TELEGRAM_RESET_SESSION`, `MTPROXY_BOT_USERNAME` | no | |

A stats message (`Stats for proxy with tag ...9647f2c7`) is matched to a proxy when its short tag is the end of the hex tag in the label. If the label has no hex tag, it is matched by host.

## API

Every `/api/*` route needs `Authorization: Bearer $API_TOKEN`.

```
GET /health
GET /api/proxies
GET /api/daily?proxy_tag=...9647f2c7&from=2026-12-01&to=2026-12-08
GET /api/hourly?proxy_tag=...&from=...&to=...
GET /api/countries?proxy_tag=...&at=2026-12-05T00:00:00   # latest snapshot at or before `at`
```

`proxy_tag` is the tag as the bot prints it (`...9647f2c7`). Interactive docs: `/docs`.

The newest message wins: the current day and hour keep growing until they end, so later messages replace earlier partial values.
