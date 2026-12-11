# DanceCoach AI backend (FastAPI + MediaPipe). Build context: ./backend
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
# Limit glibc malloc arenas: fewer threads x arenas means less retained freed memory on small hosts.
ENV MALLOC_ARENA_MAX=2
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg libgl1 libglib2.0-0 libegl1 libgles2 libgomp1 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app/backend
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .
RUN useradd -m dancecoach && mkdir -p /app/data /app/models && chown -R dancecoach /app
USER dancecoach
ENV DATA_DIR=/app/data MODELS_DIR=/app/models POSE_MODEL_AUTO_DOWNLOAD=true
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --retries=3 CMD sh -c "python -c \"import os,urllib.request;urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('PORT','8000') + '/api/v1/health')\""
CMD ["sh", "-c", "uvicorn app.main:create_app --factory --host 0.0.0.0 --port ${PORT:-8000}"]
