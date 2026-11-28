# Qovery builds this from git. Pin amd64 so Apple Silicon never ships arm64.
#
# This file builds with EITHER build context:
#   - the repository root (Dockerfile path backend/Dockerfile): the image gets `screening/`,
#     which POST /v1/ai/chat needs (see app/services/voice_turn.py) and which sits beside
#     backend/, out of reach of a backend/ context. This is the setting to use.
#   - backend/ (the previous Qovery setting): the build still succeeds, without `screening/`,
#     and /v1/ai/chat answers 503 until the service's root application path is "/".
# Before, the root-only COPY lines made the build fail outright on a backend/ context.
# The first stage only selects files; nothing but the selection reaches the final image.
FROM --platform=linux/amd64 python:3.12-slim AS source
COPY . /context
RUN mkdir /selected /optional \
    && if [ -d /context/backend/app ]; then root=/context/backend; else root=/context; fi \
    && if [ -d /context/screening ]; then cp -r /context/screening /optional/screening; \
       else echo "WARNING: no screening/ in the build context: /v1/ai/chat will answer 503." \
            "Set the service's root application path to / (Dockerfile path backend/Dockerfile)."; fi \
    && cp -r "$root/app" "$root/scripts" "$root/migrations" "$root/requirements.txt" /selected/

FROM --platform=linux/amd64 python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONPATH=/app
WORKDIR /app
COPY --from=source /selected/requirements.txt ./requirements.txt
RUN pip install -r requirements.txt
COPY --from=source /selected/app ./app
COPY --from=source /selected/scripts ./scripts
COPY --from=source /selected/migrations ./migrations
# Holds screening/ when the context is the repository root, and nothing otherwise: copying
# an empty directory adds no file and does not fail.
COPY --from=source /optional/ ./
# Run as an unprivileged user; the code stays owned by root, hence read-only for it.
RUN useradd --system --uid 10001 --no-create-home appuser
USER 10001
ARG COMMIT_ID=dev
ENV BUILD=${COMMIT_ID}
EXPOSE 8080
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080", "--no-access-log"]
