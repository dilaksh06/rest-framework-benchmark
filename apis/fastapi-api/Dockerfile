FROM python:3.14-slim@sha256:f57c4c23b985d95deea5bc5249e2f9c8a512b4cc9d5d3fd31900cbd2f5f0a604
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY requirements.txt .
# pre-built wheels only (no compiler in the image); exact versions incl. dependencies
RUN pip install --only-binary=:all: -r requirements.txt
COPY app ./app
RUN python -m compileall -q app && useradd --system --uid 10001 app
USER app
EXPOSE 8080
# 2 Uvicorn worker processes, uvloop + httptools, no access log, no Server header
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080", "--workers", "2", \
     "--loop", "uvloop", "--http", "httptools", "--no-access-log", "--no-server-header"]
