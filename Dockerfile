FROM python:3.12-slim

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY harbor/ harbor/
RUN pip install --no-cache-dir ".[postgres]" \
 && useradd --create-home --uid 10001 harbor \
 && mkdir -p /data && chown harbor /data

# SQLite lives in /data unless HARBOR_DATABASE_URL points at Postgres.
# Mount a volume there to keep the audit log across restarts.
ENV HARBOR_DB=/data/harbor.db PORT=8080
VOLUME /data
USER harbor

EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/health' % os.environ['PORT'], timeout=4)"
CMD ["sh", "-c", "exec uvicorn harbor.api:app --host 0.0.0.0 --port ${PORT}"]
