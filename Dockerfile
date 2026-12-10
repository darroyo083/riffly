FROM node:24-bookworm-slim AS frontend
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
ENV RIFFLY_DATA=/app/data RIFFLY_FRONTEND=/app/web
ENV OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
WORKDIR /app
COPY --from=frontend /usr/local/bin/node /usr/local/bin/node
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg libsndfile1 && rm -rf /var/lib/apt/lists/*
RUN useradd --system --uid 10001 --create-home riffly && install -d -o riffly -g riffly /app/data
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/riffly ./riffly
COPY --from=frontend /app/frontend/dist ./web
USER riffly
EXPOSE 8000
CMD ["uvicorn", "riffly.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
