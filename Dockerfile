FROM node:24-bookworm-slim AS frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim-bookworm
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PAPERX_FRONTEND_DIST=/app/frontend
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app ./app
COPY backend/migrations ./migrations
COPY backend/alembic.ini ./alembic.ini
COPY backend/sql/enable_passage_retrieval.sql ./sql/enable_passage_retrieval.sql
COPY backend/scripts/start_hosted.py ./scripts/start_hosted.py
COPY --from=frontend /build/dist ./frontend
USER 65534:65534
CMD ["python", "scripts/start_hosted.py"]
