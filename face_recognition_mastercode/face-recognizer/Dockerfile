# BASE_IMAGE: normally python:3.10-slim, and every package and model is downloaded. To rebuild without
# downloading anything, tag an image that already has them (docker tag <the current recognizer image>
# accesshub-recognizer-base) and set RECOGNIZER_BASE_IMAGE=accesshub-recognizer-base. The model
# downloads below are skipped when the files are already there. Keep that tag fixed.
ARG BASE_IMAGE=python:3.10-slim
FROM ${BASE_IMAGE}

WORKDIR /app

# 1. Download ArcFace recognition models FIRST so Docker caches them permanently
RUN mkdir -p /app/services && \
    if [ -s /app/services/arc.onnx ] && [ -s /app/services/det.onnx ]; then echo "ArcFace models already present"; else \
    python -c "import urllib.request, zipfile, io; print('Downloading buffalo_l models...'); resp = urllib.request.urlopen('https://github.com/deepinsight/insightface/releases/download/v0.7/buffalo_l.zip'); z = zipfile.ZipFile(io.BytesIO(resp.read())); z.extract('w600k_r50.onnx', '/app/services'); z.extract('det_10g.onnx', '/app/services')" && \
    mv /app/services/w600k_r50.onnx /app/services/arc.onnx && \
    mv /app/services/det_10g.onnx /app/services/det.onnx; \
    fi

# 1b. Anti-spoofing (liveness) model: MiniFASNetV2, Apache-2.0 (Silent-Face-Anti-Spoofing).
#     Rejects faces shown on a phone, screen or printed photo. ~1.7 MB.
RUN if [ -s /app/services/anti_spoof.onnx ]; then echo "anti-spoof model already present"; else \
    python -c "import urllib.request; urllib.request.urlretrieve('https://github.com/yakhyo/face-anti-spoofing/releases/download/weights/MiniFASNetV2.onnx', '/app/services/anti_spoof.onnx')" && \
    python -c "import os; assert os.path.getsize('/app/services/anti_spoof.onnx') > 1000000, 'anti-spoof model download failed'"; \
    fi

# 2. Install Python dependencies (cached unless requirements.txt changes)
COPY face-recognizer/requirements.txt .
# The pip cache is kept between builds (a BuildKit cache mount: not part of the image) and the install
# is tried up to 3 times. On a slow or unstable link a large CUDA wheel can arrive damaged ("THESE
# PACKAGES DO NOT MATCH THE HASHES"), which pip does not retry; a retry then repeats only that file.
RUN --mount=type=cache,target=/root/.cache/pip \
    for attempt in 1 2 3; do \
        pip install --default-timeout=300 --retries 10 -r requirements.txt && exit 0; \
        echo "pip install failed (attempt $attempt of 3), trying again"; \
    done; \
    exit 1
ENV LD_LIBRARY_PATH=/usr/local/lib/python3.10/site-packages/nvidia/cuda_runtime/lib:/usr/local/lib/python3.10/site-packages/nvidia/cublas/lib:/usr/local/lib/python3.10/site-packages/nvidia/cudnn/lib:/usr/local/lib/python3.10/site-packages/nvidia/cufft/lib:/usr/local/lib/python3.10/site-packages/nvidia/curand/lib:/usr/local/lib/python3.10/site-packages/nvidia/cuda_nvrtc/lib

# 3. Copy application code LAST (builds in ~1 second on code changes)
COPY face-recognizer /app

CMD ["python", "main.py"]
