# BASE_IMAGE: normally python:3.10-slim, and every package is downloaded. To rebuild without downloading
# anything, tag an image that already has the packages (docker tag <the current detector image>
# accesshub-detector-base) and set DETECTOR_BASE_IMAGE=accesshub-detector-base: pip then finds
# everything installed and only the code is copied in. Keep that tag fixed so builds do not stack up.
ARG BASE_IMAGE=python:3.10-slim
FROM ${BASE_IMAGE}

WORKDIR /app

COPY object-detector/requirements.txt ./
# TORCH_INDEX empty (the default) installs PyPI's torch, the CUDA build, which brings about 3 GB of
# NVIDIA libraries. docker-compose.cpu.yml (machines without an NVIDIA GPU) sets it to PyTorch's CPU
# index instead: about 200 MB, the same torch version and the same results on a CPU.
ARG TORCH_INDEX=
ARG TORCH_SPEC="torch==2.14.1 torchvision==0.29.2"
# Large wheels (torch/ultralytics deps) time out on slow links with pip's 15s default; allow 5 min
# per read. A download can also arrive damaged on a slow or unstable link ("THESE PACKAGES DO NOT
# MATCH THE HASHES"), which pip does not retry. So the pip cache is kept between builds (a BuildKit
# cache mount: not part of the image) and the install is tried up to 3 times; a retry then only
# repeats the file that failed instead of the whole 3 GB.
# With TORCH_INDEX only torch/torchvision themselves come from it (--no-deps); their dependencies
# then come from PyPI (the installed +cpu torch already satisfies TORCH_SPEC). Taking the
# dependencies from the PyTorch index too broke on 2026-12-22: its typing_extensions 4.16.0 wheel is
# rejected for a name mismatch, and the source fallback needs flit_core, which that index lacks.
RUN --mount=type=cache,target=/root/.cache/pip \
    set -e; \
    if [ -n "$TORCH_INDEX" ]; then \
        pip install --default-timeout=300 --retries 10 --no-deps $TORCH_SPEC --index-url "$TORCH_INDEX"; \
        pip install --default-timeout=300 --retries 10 $TORCH_SPEC; \
    fi; \
    for attempt in 1 2 3; do \
        pip install --default-timeout=300 --retries 10 -r requirements.txt && exit 0; \
        echo "pip install failed (attempt $attempt of 3), trying again"; \
    done; \
    exit 1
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
