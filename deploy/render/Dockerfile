# syntax=docker/dockerfile:1
# The web app and the API in one container, for hosts that run a single container. Build from the project root.
FROM ghcr.io/astral-sh/uv:0.10.7 AS uv
FROM caddy:2-alpine AS caddy

FROM node:22-alpine AS web
WORKDIR /src
COPY frontend/package.json frontend/package-lock.json frontend/.npmrc ./
RUN npm ci
COPY frontend .
RUN npm run build

FROM python:3.13-slim AS build
COPY --from=uv /uv /usr/local/bin/uv
# A plain copy drops the file capability, which hosts without that capability refuse to run.
COPY --from=caddy /usr/bin/caddy /tmp/caddy
RUN cp /tmp/caddy /usr/local/bin/caddy
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /srv
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev

FROM python:3.13-slim
RUN useradd --system --uid 10001 --no-create-home fraudshield \
  && install -d -o fraudshield -g fraudshield -m 0750 /data \
  && test -s /etc/ssl/certs/ca-certificates.crt
WORKDIR /srv
COPY --from=build /srv/.venv ./.venv
COPY --from=build /usr/local/bin/caddy /usr/local/bin/caddy
COPY backend/alembic.ini ./
COPY backend/app ./app
COPY backend/migrations ./migrations
RUN .venv/bin/python -m compileall -q app
COPY deploy/render/Caddyfile frontend/site.caddy /etc/caddy/
COPY deploy/render/start.sh /start.sh
COPY --from=web /src/dist /web
# Simulated data only: demo mode is as strict as production, but keeps sign-in limits in memory instead of Redis.
ENV PATH=/srv/.venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 MALLOC_ARENA_MAX=2 \
  FS_ENV=demo FS_REDIS_URL=memory:// FS_ALLOW_REGISTRATION=false FS_DATA_DIR=/data FS_FILE_STORE=database \
  FS_MAX_UPLOAD_MB=5 FS_DB_POOL_SIZE=5 FS_DEMO_VISITOR_EMAIL=viewer@meridian.example PGSSLROOTCERT=/etc/ssl/certs/ca-certificates.crt \
  FS_API_UPSTREAM=127.0.0.1:8000 FS_WEB_ROOT=/web XDG_DATA_HOME=/tmp XDG_CONFIG_HOME=/tmp
USER fraudshield
EXPOSE 10000
CMD ["bash", "/start.sh"]
