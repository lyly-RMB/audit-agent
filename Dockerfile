# syntax=docker/dockerfile:1
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# OpenCV (via RapidOCR) and onnxruntime need these at import time on slim images
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.lock ./
RUN pip install -r requirements.lock

COPY . .

RUN useradd --create-home --uid 10001 o2 \
    && chown -R o2:o2 /app
USER o2

ENTRYPOINT ["python", "app.py"]
CMD ["--help"]
