# mtproxybot_stats

Telegram userbot that collects @MTProxybot stats for your proxies into SQLite and serves them over HTTP.

On start it scans the chat with the bot backwards and imports every past stats message of the configured proxies. Then every UTC hour it runs `/myproxies → <proxy> → Stats` for each proxy.

## Environment

| Variable | Required | Meaning |
|---|---|---|
| `TELEGRAM_API_ID`, `TELEGRAM_API_HASH` | yes | from my.telegram.org |
| `MTPROXY_PROXIES` | yes | proxy button labels exactly as `/myproxies` shows them, separated by `,` `;` or newlines, e.g. `tg-proxy.link b924f0c4...9647f2c7, tele-connect.app 1a2b...6306eac1`. `MTPROXY_PROXY_LABEL` (one proxy) still works. |
| `API_TOKEN` | yes | bearer token for the API and the login page; without it both are off |
| `API_HOST` / `API_PORT` | no | default `127.0.0.1` / `8080` |
| `BACKFILL_MAX_MESSAGES` | no | most history messages scanned per start (default 20000); the scan continues on the next start |
| `DATABASE_URL` | no | default `sqlite+aiosqlite:///./mtproxybot_stats.db` |
| `TELEGRAM_WORKDIR`, `TELEGRAM_SESSION_NAME`, `TELEGRAM_IPV6`, `TELEGRAM_RESET_SESSION`, `MTPROXY_BOT_USERNAME` | no | |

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

## Login and deploy (Docker)

Everything that must survive a restart is in `/data`: the Telegram session (`mtproxy_stats.session`) and the SQLite database. Persist that directory; the compose file maps it to `./data`.

Login happens in the browser, not in the console:

1. Put the variables in `.env` (see above), including `API_TOKEN`. Start it: `docker compose up -d`.
2. Open `http://<host>:8080/login` and enter the API token.
3. Scan the QR code: Telegram on your phone → Settings → Devices → Link Desktop Device.
4. If the account has two-step verification, the page asks for the password. It is sent once to Telegram and never stored.
5. The page shows "Logged in" and the bot starts collecting. The session is saved in `/data`, so restarts don't need a new login.

Until you log in, the bot just waits; stats routes of the API already work.

If login breaks (auth key errors), run once with `TELEGRAM_RESET_SESSION=1` to delete the session, log in again, then remove the variable. Otherwise every start deletes the session.

Open `/login` only over HTTPS (e.g. a domain in Coolify, or a reverse proxy): the token and the 2FA password are sent in the request.

The API is published on `127.0.0.1:8080` only. Put a reverse proxy with TLS in front of it before exposing it, since the token is sent in a header.

Without Docker: `uv run mtproxybot-stats`. Set `TELEGRAM_WORKDIR` and `DATABASE_URL` to choose where the session and database go.
