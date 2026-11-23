# PlanCo in one container: the API and the built app screens on port 8000.
# Everything users make (database, uploads, exports) is written to /data: mount a persistent volume there.
FROM node:20-bookworm-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    KBP_DATA_DIR=/data \
    KBP_SEED_DEMO=0
# the drawing PDFs use DejaVu Sans on Linux (else plain Helvetica, without ± and other signs)
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core && rm -rf /var/lib/apt/lists/*
WORKDIR /app/backend
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app ./app
COPY --from=web /web/dist /app/frontend/dist
RUN useradd --create-home planco && mkdir -p /data && chown planco /data
USER planco
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s \
  CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('PORT', '8000') + '/api/health', timeout=4)"
# behind the HTTPS proxy: trust its X-Forwarded-* headers so the visitor's address is seen (sign-up / demo limits use it)
# PORT: set by hosts such as Render; 8000 otherwise
CMD uvicorn app.main:build --factory --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips "*"
