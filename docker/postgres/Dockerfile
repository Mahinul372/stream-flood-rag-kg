# PostgreSQL 16 with PostGIS (from the postgis image) + pgvector
# (Debian/PGDG package). Extensions are created by init/01_extensions.sql
# on first database initialisation.
#
# Base bumped 16-3.4 -> 16-3.7 on 2026-12-20: the 16-3.4 image is
# Debian bullseye based and PGDG has removed the bullseye-pgdg suite
# (apt-get update fails with a 404 / "does not have a Release file"
# on any machine, verified in the authoring VM). 16-3.7 is Debian
# trixie based (PostgreSQL 16.16, PostGIS 3.7.0); the exact apt RUN
# below was verified there via a sandbox chroot equivalent and the
# resulting image initialised with postgis 3.7.0 + vector 1.0.0.
# An exact `docker build` / `podman build` of this file is still
# unverified: Buildah in the sandbox cannot chown the base image's
# VOLUME mountpoint (EPERM), so it fails before the RUN step.
# See docs/DOCKER_INTEGRATION_RUNBOOK.md.

FROM postgis/postgis:16-3.7

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        "postgresql-${PG_MAJOR}-pgvector" \
    && rm -rf /var/lib/apt/lists/*

COPY docker/postgres/init/ /docker-entrypoint-initdb.d/
