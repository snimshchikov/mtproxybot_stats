FROM ghcr.io/astral-sh/uv:python3.13-bookworm-slim

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Dependencies first, for layer caching
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

COPY mtproxybot_stats ./mtproxybot_stats
COPY main.py readme.md ./
RUN uv sync --locked --no-dev

# Session file and SQLite database live here: mount a volume on /data
ENV PATH="/app/.venv/bin:$PATH" \
    TELEGRAM_WORKDIR=/data \
    DATABASE_URL=sqlite+aiosqlite:////data/mtproxybot_stats.db \
    API_HOST=0.0.0.0 \
    API_PORT=8080

RUN mkdir -p /data
VOLUME ["/data"]
EXPOSE 8080

CMD ["mtproxybot-stats"]
