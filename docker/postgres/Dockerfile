# PostgreSQL 16 with PostGIS (from the postgis image) + pgvector
# (Debian/PGDG package). Extensions are created by init/01_extensions.sql
# on first database initialisation. Base 16-3.7 (Debian trixie,
# PostgreSQL 16.16, PostGIS 3.7.0); exact build verified in GitHub Actions.

FROM postgis/postgis:16-3.7

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        "postgresql-${PG_MAJOR}-pgvector" \
    && rm -rf /var/lib/apt/lists/*

COPY docker/postgres/init/ /docker-entrypoint-initdb.d/
