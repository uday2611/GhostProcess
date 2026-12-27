FROM node:22-bookworm-slim AS ui
WORKDIR /build/frontend
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim-bookworm
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=10000
COPY backend/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
COPY backend/app/ backend/app/
COPY --from=ui /build/frontend/dist/ frontend/dist/
USER 10001:10001
EXPOSE 10000
CMD ["sh", "-c", "exec python -m uvicorn app.web:create_app --app-dir backend --factory --host 0.0.0.0 --port \"$PORT\" --workers 1 --no-proxy-headers --limit-concurrency 64 --timeout-graceful-shutdown 60"]
