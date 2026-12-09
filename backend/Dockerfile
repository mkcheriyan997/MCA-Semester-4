# Portable EthicLens backend image (prepared in F1, used for later deployment).
FROM python:3.10-slim-bookworm@sha256:5be5aaecb962a41567bc8041f1e9e3432cb085b037fe057f9a562630b2e4b370

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    ETHICLENS_RUNTIME=container OTEL_SDK_DISABLED=true

WORKDIR /srv/backend
COPY requirements.txt requirements.lock ./
RUN pip install --no-deps -r requirements.lock \
    && pip check
COPY alembic.ini pyproject.toml ./
COPY app ./app
COPY migrations ./migrations

RUN useradd --system --uid 10001 --no-create-home ethiclens
USER ethiclens
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --retries=5 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health/live', timeout=2).status==200 else 1)"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
