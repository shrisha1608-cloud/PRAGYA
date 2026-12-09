FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PRAGYA_ENV=production \
    PRAGYA_SEED_DIR=/app/seed_data \
    PRAGYA_DATA_DIR=/var/data/pragya

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend ./backend
COPY rag ./rag
COPY reasoning ./reasoning
COPY llm ./llm
COPY eval ./eval
COPY tools ./tools

# Ship read-only seed of the active index generation + baseline state.
# On first boot, backend/seed_bootstrap.py copies & SHA-256-verifies into PRAGYA_DATA_DIR.
COPY data/index/index_manifest.json ./seed_data/index/index_manifest.json
COPY data/index/generations/gen_4 ./seed_data/index/generations/gen_4
COPY data/state/document_registry.json ./seed_data/state/document_registry.json
COPY data/state/eval_report.json ./seed_data/state/eval_report.json

RUN useradd --create-home --shell /bin/bash pragya \
    && mkdir -p /var/data/pragya \
    && chown -R pragya:pragya /app /var/data/pragya \
    && chmod -R a-w /app/seed_data

USER pragya

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)" || exit 1

# HARD CONSTRAINT: Single worker (--workers 1) required because FAISS index cache,
# answer_id store, rate-limit buckets, and JSON file locks are in-process.
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
