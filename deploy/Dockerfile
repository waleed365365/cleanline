# Build from the guard/ folder:  docker build -f deploy/Dockerfile -t number-guard .
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt gunicorn==23.0.0
COPY . .
RUN python -m guard.mock_data
ENV PORT=5050 HOST=0.0.0.0
EXPOSE 5050
# One worker: the pool state lives in memory. Threads keep the live stream (SSE) from blocking.
CMD ["sh", "-c", "gunicorn -w 1 -k gthread --threads 16 --timeout 0 -b 0.0.0.0:${PORT} app:app"]
