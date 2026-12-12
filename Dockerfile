ARG RIFFLY_RUNTIME=python:3.12-slim-bookworm
FROM node:24-bookworm-slim AS frontend
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM ${RIFFLY_RUNTIME}
ARG RIFFLY_LOCAL_RUNTIME=none
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
ENV RIFFLY_DATA=/app/data RIFFLY_FRONTEND=/app/web
ENV OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
WORKDIR /app
COPY --from=frontend /usr/local/bin/node /usr/local/bin/node
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg libsndfile1 && rm -rf /var/lib/apt/lists/*
RUN useradd --system --uid 10001 --create-home riffly && install -d -o riffly -g riffly /app/data
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
RUN if [ "$RIFFLY_LOCAL_RUNTIME" != none ]; then \
      pip install --no-cache-dir "$RIFFLY_LOCAL_RUNTIME==1.23.2" "scipy==1.16.3" && \
      pip install --no-cache-dir --no-deps "demucs-onnx @ https://github.com/HRSadeghi/demucs-onnx/archive/757ab9face37c20edd2e08ac82410da82320763b.zip#subdirectory=python"; \
    fi
RUN if [ "$RIFFLY_LOCAL_RUNTIME" = onnxruntime-gpu ]; then \
      pip install --no-cache-dir --no-deps audio-separator==0.49.1 && \
      pip install --no-cache-dir beartype==0.18.5 einops==0.8.2 librosa==0.11.0 rotary-embedding-torch==0.6.1 dettato==2.0.1; \
    fi
RUN if [ "$RIFFLY_LOCAL_RUNTIME" = onnxruntime-gpu ]; then \
      pip install --no-cache-dir --no-deps muscriptor==0.4.0; \
    fi
COPY backend/riffly ./riffly
COPY --from=frontend /app/frontend/dist ./web
USER riffly
EXPOSE 8000
CMD ["uvicorn", "riffly.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
