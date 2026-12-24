# API i migracije. Gradi se iz korena repoa: vidi compose.server.yml i docs/SERVER.md.
FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76 AS packages
COPY docker/server/api.lock /api.lock
RUN pip install --no-cache-dir --disable-pip-version-check --no-deps --require-hashes \
    --prefix /install -r /api.lock

FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76
COPY --from=packages /install /usr/local
# Isti raspored foldera kao u repou: config.py i migracije traze putanje u odnosu na sebe.
WORKDIR /app/apps/api
COPY docker/server/require-env.sh /app/require-env.sh
COPY packages/travelcore/src /app/packages/travelcore/src
COPY apps/api/alembic.ini ./
COPY apps/api/migrations ./migrations
COPY apps/api/src ./src
ENV PYTHONPATH=/app/apps/api/src:/app/packages/travelcore/src \
    PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    REQUIRED_ENV="DATABASE_URL INGEST_DATABASE_URL INGEST_API_KEY ADMIN_API_KEY CORS_ALLOWED_ORIGINS FORWARDED_ALLOW_IPS"
USER 10001:10001
EXPOSE 8080
ENTRYPOINT ["sh", "/app/require-env.sh"]
# Jedan proces: brojaci zahteva i kes odgovora su u memoriji procesa (rate_limit.py).
CMD ["python", "-m", "uvicorn", "travelapi.app:app", "--host", "0.0.0.0", "--port", "8080", "--no-server-header"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=4)"]
