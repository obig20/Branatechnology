FROM python:3.12-slim

WORKDIR /app

ARG REQUIREMENT_FILE=requirements/prod.txt

# System deps (includes postgresql-client for verified pg_dump/pg_restore backups)
RUN apt-get -o Acquire::ForceIPv4=true update && apt-get -o Acquire::ForceIPv4=true install -y --no-install-recommends \
    libpq-dev gcc curl postgresql-client \
    && rm -rf /var/lib/apt/lists/*

COPY requirements/ ./requirements/
RUN pip install --no-cache-dir -r ${REQUIREMENT_FILE}

# Create unprivileged application user
RUN groupadd -g 10001 dailyclose && \
    useradd -u 10001 -g dailyclose -s /bin/false -m dailyclose

COPY . .

RUN mkdir -p /var/backups/dailyclose && \
    chown -R dailyclose:dailyclose /app /var/backups/dailyclose

USER dailyclose

ENV PYTHONPATH=/app

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8000\")}/health').read()" || exit 1

CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]

