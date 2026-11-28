# Qovery builds this from git. Pin amd64 so Apple Silicon never ships arm64.
FROM --platform=linux/amd64 python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY app ./app
COPY scripts ./scripts
COPY migrations ./migrations
# Run as an unprivileged user; the code stays owned by root, hence read-only for it.
RUN useradd --system --uid 10001 --no-create-home appuser
USER 10001
ARG COMMIT_ID=dev
ENV BUILD=${COMMIT_ID}
EXPOSE 8080
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080", "--no-access-log"]
