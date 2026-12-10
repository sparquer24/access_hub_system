FROM python:3.10-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl unzip \
    libglib2.0-0 libgl1 libsm6 libxext6 libxrender1 libxcb1 \
    && rm -rf /var/lib/apt/lists/*

# 1. Download recognition models FIRST so Docker caches them permanently
RUN mkdir -p /app/app/utils && \
    curl -L "https://github.com/deepinsight/insightface/releases/download/v0.7/buffalo_l.zip" \
    -o /tmp/buffalo_l.zip && \
    unzip /tmp/buffalo_l.zip w600k_r50.onnx det_10g.onnx -d /tmp/ && \
    mv /tmp/w600k_r50.onnx /app/app/utils/arc.onnx && \
    mv /tmp/det_10g.onnx /app/app/utils/det.onnx && \
    rm /tmp/buffalo_l.zip

# 2. Install Python dependencies (cached unless requirements.txt changes)
# CPU-only PyTorch first: the backend has no GPU, and the default (CUDA) build that
# ultralytics would pull in adds ~4 GB of unused NVIDIA libraries to the image.
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu \
    --extra-index-url https://pypi.org/simple torch torchvision
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 3. Copy application code LAST (builds in ~1 second on code changes)
COPY . .

ENV HOST=0.0.0.0
ENV PORT=5001
EXPOSE 5001

CMD ["gunicorn", "-c", "gunicorn.conf.py", "wsgi:app"]
