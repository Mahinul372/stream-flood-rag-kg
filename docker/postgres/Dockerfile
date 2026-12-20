# PostgreSQL 16 with PostGIS (from the postgis image) + pgvector
# (Debian/PGDG package). Extensions are created by init/01_extensions.sql
# on first database initialisation.
#
# Not build-tested in the audit VM (Docker unavailable there); verify
# the pgvector package name resolves on the first real build.

FROM postgis/postgis:16-3.4

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        "postgresql-${PG_MAJOR}-pgvector" \
    && rm -rf /var/lib/apt/lists/*

COPY docker/postgres/init/ /docker-entrypoint-initdb.d/
