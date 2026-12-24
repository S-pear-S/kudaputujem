# Skreper. Nema podrazumevanu komandu za obilazak: bez argumenata samo ispise pomoc.
FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76 AS packages
COPY docker/server/scraper.lock /scraper.lock
RUN pip install --no-cache-dir --disable-pip-version-check --no-deps --require-hashes \
    --prefix /install -r /scraper.lock

FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76
COPY --from=packages /install /usr/local
WORKDIR /app/apps/scrapers
COPY packages/travelcore/src /app/packages/travelcore/src
COPY apps/scrapers/src ./src
ENV PYTHONPATH=/app/apps/scrapers/src:/app/packages/travelcore/src \
    PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER 10001:10001
ENTRYPOINT ["python", "-m", "travelscrape.cli"]
CMD ["--help"]
