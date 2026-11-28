# syntax=docker/dockerfile:1
# Builds natively on amd64 and arm64; release target is linux/amd64.
FROM denoland/deno:bin AS deno

FROM python:3.12-slim-bookworm AS base
ARG TARGETARCH
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    VIRTUAL_ENV=/opt/venv \
    PATH=/opt/venv/bin:$PATH \
    PIP_DISABLE_PIP_VERSION_CHECK=1
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg ca-certificates \
 && rm -rf /var/lib/apt/lists/*
# denoland/deno:bin is published per architecture; BuildKit picks the one matching TARGETARCH.
COPY --from=deno /deno /usr/local/bin/deno
RUN echo "Building for ${TARGETARCH:-native}" && deno --version && ffmpeg -version | head -1
# One virtualenv that the app updates at runtime (yt-dlp lives here).
RUN python -m venv /opt/venv
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt \
 && pip install --no-cache-dir -U "yt-dlp[default]"
WORKDIR /app
COPY app ./app
COPY static ./static

FROM base AS test
COPY requirements-dev.txt /tmp/requirements-dev.txt
RUN pip install --no-cache-dir -r /tmp/requirements-dev.txt
COPY tests ./tests
CMD ["python", "-m", "pytest", "-q"]

FROM base AS runtime
EXPOSE 50000
VOLUME ["/data"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:50000/healthz', timeout=4).status == 200 else 1)"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "50000", "--no-access-log"]
