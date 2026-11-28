# Qovery builds this from git. Pin amd64 so Apple Silicon never ships arm64.
#
# Build context: the REPOSITORY ROOT, not backend/. POST /v1/ai/chat needs the
# `screening/` package (see app/services/voice_turn.py), which sits beside
# backend/, not inside it, so COPY can only reach it when the context is the
# repo root. The Qovery service's build-context ("root path") setting for
# this Dockerfile must be "/" (repo root); the Dockerfile path itself stays
# "backend/Dockerfile". Building with backend/ as the context (the previous
# setup) copies only backend/app, which is why /v1/ai/chat answered 503 in
# production (see backend/README.md, "Before this can be deployed").
FROM --platform=linux/amd64 python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONPATH=/app
WORKDIR /app
COPY backend/requirements.txt ./requirements.txt
RUN pip install -r requirements.txt
COPY backend/app ./app
COPY backend/scripts ./scripts
COPY backend/migrations ./migrations
COPY screening ./screening
# Run as an unprivileged user; the code stays owned by root, hence read-only for it.
RUN useradd --system --uid 10001 --no-create-home appuser
USER 10001
ARG COMMIT_ID=dev
ENV BUILD=${COMMIT_ID}
EXPOSE 8080
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080", "--no-access-log"]
