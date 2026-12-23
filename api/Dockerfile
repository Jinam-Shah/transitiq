# TransitIQ API image (D-032): only the API's dependencies, the API code and the small ML
# modules it imports (no Airflow, dbt, PyIceberg or DuckDB).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONPATH=/app/api/src:/app/pipelines/src \
    TRANSITIQ_MODEL_DIR=/app/model \
    TRANSITIQ_GTFS_DIR=/gtfs

# LightGBM needs the OpenMP runtime
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements-api.txt ./
RUN pip install -r requirements-api.txt
COPY api/src ./api/src
COPY pipelines/src/transitiq_pipelines/__init__.py ./pipelines/src/transitiq_pipelines/
COPY pipelines/src/transitiq_pipelines/ml/__init__.py pipelines/src/transitiq_pipelines/ml/model.py pipelines/src/transitiq_pipelines/ml/evaluate.py ./pipelines/src/transitiq_pipelines/ml/

RUN useradd --uid 10001 --no-create-home api \
    && mkdir -p /gtfs && chown api /gtfs
# /gtfs: the MBTA schedule, downloaded and compacted daily for door-to-door trips (D-037);
# a fresh named volume copies this folder's owner, so the API user can write to it
USER api
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')"
CMD ["python", "-m", "uvicorn", "transitiq_api.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
