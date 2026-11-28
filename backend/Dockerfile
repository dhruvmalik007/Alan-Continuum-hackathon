# Qovery builds this from git. Pin amd64 so Apple Silicon never ships arm64.
FROM --platform=linux/amd64 python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
ARG COMMIT_ID=dev
ENV BUILD=${COMMIT_ID}
EXPOSE 8080
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
