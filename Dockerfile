# Application image (dashboard today; ingestion/consumer placeholders
# share it via Compose profiles).
#
# Honest scope: copies the verified source-agnostic packages and static
# artifacts. It does not claim source ingestion works — FFWC/NASA/ReliefWeb
# access is gated (see DATA_AUDIT.md) and the dashboard starts in an
# empty/blocked state. .dockerignore excludes local secrets/data.
#
# Not build-tested in the audit VM (Docker unavailable there).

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

# Default: serve the dashboard (honest empty/blocked state until source
# access gates pass). Override with e.g. `python -m dashboard.app --help`.
CMD ["streamlit", "run", "dashboard/app.py", "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true"]
