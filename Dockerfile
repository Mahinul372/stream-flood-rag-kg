# Application image (dashboard + ingestion/consumer/dbt workers).
#
# Copies the River Severn packages, corpus, results and EA sample.
# .dockerignore excludes local secrets/cache (raw NRFA data must
# never enter an image). Build/run verified 2026-12-20 (Podman sandbox).

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HOME=/tmp

WORKDIR /app

COPY requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY . ./

RUN useradd --uid 10001 --create-home --home-dir /tmp/appuser appuser \
    && chown -R appuser:appuser /app
USER appuser

EXPOSE 8501

HEALTHCHECK --interval=15s --timeout=5s --retries=8 --start-period=30s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health', timeout=3)" || exit 1

# Default: serve the Severn dashboard (reads Postgres/Neo4j when
# configured; honest empty state otherwise).
CMD ["streamlit", "run", "dashboard/app.py", "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true"]
