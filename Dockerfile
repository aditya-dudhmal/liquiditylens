FROM node:24-alpine AS frontend
WORKDIR /build
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
ENV PYTHONPATH=/app/backend PYTHONDONTWRITEBYTECODE=1 LIQUIDITYLENS_PUBLIC_DEMO=1 LIQUIDITYLENS_DIST=/app/dist PORT=10000
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend ./backend
COPY --from=frontend /build/dist ./dist
USER 65534
EXPOSE 10000
CMD ["sh", "-c", "exec uvicorn liquiditylens.main:app --host 0.0.0.0 --port ${PORT:-10000}"]
