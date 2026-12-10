FROM python:3.10-slim

WORKDIR /app

# 1. Download ArcFace recognition models FIRST so Docker caches them permanently
RUN mkdir -p /app/services && \
    python -c "import urllib.request, zipfile, io; print('Downloading buffalo_l models...'); resp = urllib.request.urlopen('https://github.com/deepinsight/insightface/releases/download/v0.7/buffalo_l.zip'); z = zipfile.ZipFile(io.BytesIO(resp.read())); z.extract('w600k_r50.onnx', '/app/services'); z.extract('det_10g.onnx', '/app/services')" && \
    mv /app/services/w600k_r50.onnx /app/services/arc.onnx && \
    mv /app/services/det_10g.onnx /app/services/det.onnx

# 1b. Anti-spoofing (liveness) model: MiniFASNetV2, Apache-2.0 (Silent-Face-Anti-Spoofing).
#     Rejects faces shown on a phone, screen or printed photo. ~1.7 MB.
RUN python -c "import urllib.request; urllib.request.urlretrieve('https://github.com/yakhyo/face-anti-spoofing/releases/download/weights/MiniFASNetV2.onnx', '/app/services/anti_spoof.onnx')" && \
    python -c "import os; assert os.path.getsize('/app/services/anti_spoof.onnx') > 1000000, 'anti-spoof model download failed'"

# 2. Install Python dependencies (cached unless requirements.txt changes)
COPY face-recognizer/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
ENV LD_LIBRARY_PATH=/usr/local/lib/python3.10/site-packages/nvidia/cuda_runtime/lib:/usr/local/lib/python3.10/site-packages/nvidia/cublas/lib:/usr/local/lib/python3.10/site-packages/nvidia/cudnn/lib:/usr/local/lib/python3.10/site-packages/nvidia/cufft/lib:/usr/local/lib/python3.10/site-packages/nvidia/curand/lib:/usr/local/lib/python3.10/site-packages/nvidia/cuda_nvrtc/lib

# 3. Copy application code LAST (builds in ~1 second on code changes)
COPY face-recognizer /app

CMD ["python", "main.py"]
