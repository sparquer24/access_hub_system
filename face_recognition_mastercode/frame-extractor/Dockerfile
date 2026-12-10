FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y --no-install-recommends \
    python3 python3-pip python3-dev \
    python3-gi python3-gi-cairo \
    gir1.2-gstreamer-1.0 \
    gir1.2-gst-plugins-base-1.0 \
    gstreamer1.0-plugins-base \
    gstreamer1.0-plugins-good \
    gstreamer1.0-plugins-bad \
    gstreamer1.0-plugins-ugly \
    gstreamer1.0-libav \
    gstreamer1.0-tools \
    gstreamer1.0-rtsp \
    libgstreamer1.0-dev \
    libgstreamer-plugins-base1.0-dev \
    libcairo2-dev \
    libgirepository1.0-dev \
    pkg-config gcc \
    && apt-get clean && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/app
COPY frame-extractor/requirements.txt .
RUN pip install --no-cache-dir --break-system-packages -r requirements.txt

COPY frame-extractor /opt/app

CMD ["python3", "main.py"]
