# Production image for the CRM FastAPI backend.
# Works on docker compose (docker-compose.yml), Google Cloud Run, Fly.io, Railway or any
# container host. (Render runs the Python runtime from render.yaml, not this file.)
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Install deps first so layer caching survives code changes.
COPY requirements-prod.txt .
RUN pip install --no-cache-dir -r requirements-prod.txt

COPY . .

# Run as an unprivileged user. /app/uploads is created here so a named volume
# mounted on it starts out owned by that user.
RUN useradd --system --uid 10001 --home /app crm \
    && mkdir -p /app/uploads \
    && chown -R crm:crm /app/uploads
USER crm

# Cloud Run injects $PORT; default to 8080 for local `docker run`.
ENV PORT=8080
EXPOSE 8080

# One worker on purpose: quote conversion and stock locks are in-process
# (_ORDER_LOCKS), so scale with a bigger machine, not more workers.
# Shell form so ${PORT} expands at runtime.
CMD uvicorn server:app --host 0.0.0.0 --port ${PORT} --workers 1 --no-server-header
