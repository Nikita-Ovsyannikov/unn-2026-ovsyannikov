FROM python:3.14-alpine
COPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY bot/ bot/
COPY migrations/ migrations/
ENV DATABASE_PATH=/data/database.sqlite
ENV MIGRATIONS_DIR=/app/migrations
ENV PYTHONPATH=/app
VOLUME /data
CMD ["uv", "run", "--frozen", "--no-dev", "--no-sync", "python", "-u", "-m", "bot"]
