# Application image (dashboard today; ingestion/consumer placeholders
# share it via Compose profiles).
#
# Honest scope: copies the River Severn packages and static artifacts.
# The dashboard starts in an honest empty state until real records are
# supplied. .dockerignore excludes local secrets/data (raw NRFA data
# must never enter an image).
#
# Not build-tested in the VM (Docker unavailable there); service
# integration is unverified.

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HOME=/tmp

WORKDIR /app

COPY requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY common ./common
COPY ingestion ./ingestion
COPY streaming ./streaming
COPY warehouse ./warehouse
COPY knowledge_graph ./knowledge_graph
COPY prediction ./prediction
COPY rag ./rag
COPY dashboard ./dashboard
COPY monitoring ./monitoring
COPY scripts ./scripts
COPY docs ./docs
COPY README.md DATA_AUDIT.md PROGRESS.md REPORT.md data_source_inventory.csv ./

RUN useradd --uid 10001 --create-home --home-dir /tmp/appuser appuser \
    && chown -R appuser:appuser /app
USER appuser

EXPOSE 8501

HEALTHCHECK --interval=15s --timeout=5s --retries=8 --start-period=30s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health', timeout=3)" || exit 1

# Default: serve the Severn dashboard (honest empty state until real
# records are supplied). Override with e.g. `python -m dashboard.app --help`.
CMD ["streamlit", "run", "dashboard/app.py", "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true"]
