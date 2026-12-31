# Personal AI API for Northflank. Build context = repo root:
#   docker build -f api/Dockerfile .
FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PORT=8000 \
    PA_CUTOUT_MODEL_PATH=/app/models/u2netp.onnx OMP_NUM_THREADS=1
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates ffmpeg \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --home-dir /app app
WORKDIR /app
COPY api/requirements.txt ./api/requirements.txt
RUN python -m pip install --no-cache-dir -r api/requirements.txt
COPY --chown=app:app personal_ai ./personal_ai
COPY --chown=app:app api ./api
COPY --chown=app:app scripts/sqlite_backup.py ./scripts/sqlite_backup.py
# u2netp background cutout (4.7MB, Apache-2.0) baked in at build so
# background-change works offline/free and the photo stays on-server.
RUN mkdir -p /app/models /app/data && python -c "import hashlib,urllib.request; data=urllib.request.urlopen('https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2netp.onnx',timeout=120).read(); assert hashlib.sha256(data).hexdigest()=='309c8469258dda742793dce0ebea8e6dd393174f89934733ecc8b14c76f4ddd8', 'u2netp checksum mismatch'; open('/app/models/u2netp.onnx','wb').write(data)" && chown -R app:app /app
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('PORT','8000')+'/health',timeout=3).read()" || exit 1
CMD ["sh", "-c", "exec uvicorn api.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
