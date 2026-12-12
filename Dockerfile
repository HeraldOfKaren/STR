
FROM node:26-bookworm-slim AS frontend-build
WORKDIR /build/frontend
ENV CI=true

COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.14-slim-bookworm
WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080 \
    DATABASE_URL=sqlite:////data/str.db

COPY backend/requirements.txt ./requirements.txt
RUN python -m pip install --no-cache-dir -r requirements.txt

COPY backend/src/ ./backend/src/
COPY backend/alembic.ini ./backend/alembic.ini
COPY backend/migrations/ ./backend/migrations/
COPY --from=frontend-build /build/frontend/dist/frontend/browser/ ./frontend/dist/frontend/browser/

RUN mkdir -p /data && chown 10001:10001 /data
USER 10001:10001

EXPOSE 8080

ARG BUILD_SHA=local
ENV BUILD_SHA=${BUILD_SHA}
CMD ["sh", "-c", "python -m alembic -c backend/alembic.ini upgrade head && exec python -m uvicorn backend.src.web:app --workers 1 --no-proxy-headers --host 0.0.0.0 --port \"${PORT:-8080}\""]
