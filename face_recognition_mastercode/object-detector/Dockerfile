FROM python:3.10-slim

WORKDIR /app

COPY object-detector/requirements.txt ./
# Large wheels (torch/ultralytics deps) time out on slow links with pip's 15s
# default; allow 5 min per read and retry instead of failing the whole build.
RUN pip install --no-cache-dir --default-timeout=300 --retries 10 -r requirements.txt
# Stage metrics (utils/stage_metrics.py). Its own layer so adding it doesn't invalidate the
# multi-GB torch/ultralytics layer above.
RUN pip install --no-cache-dir redis==5.0.8

# ultralytics pulls in full opencv-python, which needs libGL at import time
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

COPY object-detector/ ./

# Pre-cache lightweight YOLO person detector weights for offline/container runtime
RUN python -c "import os, shutil; from ultralytics import YOLO; YOLO('yolov8n.pt'); os.makedirs('models', exist_ok=True); os.path.exists('models/yolov8n.pt') or shutil.move('yolov8n.pt', 'models/yolov8n.pt')"

CMD ["python", "main.py"]
