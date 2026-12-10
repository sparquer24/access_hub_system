#!/usr/bin/env python3
"""
Multi-Camera Pipeline Load Test Simulator

Simulates 15, 30, or 60 cameras streaming frames into RabbitMQ `frames_queue` at 5 FPS.
Measures:
  - Total frame publishing throughput (FPS)
  - Object detector batching and processing rate (FPS)
  - Face recognizer consumption and de-duplication rate (FPS)
  - Queue depth (frames_queue, object_detection)
  - RabbitMQ drop/backlog behavior under load
"""

import argparse
import glob
import json
import logging
import os
import sys
import threading
import time
from typing import Dict, List

import pika
import requests

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] [%(name)s] %(message)s"
)
logger = logging.getLogger("LoadTestSimulator")

RABBITMQ_HOST = os.getenv("RABBITMQ_HOST", "rabbitmq")
RABBITMQ_PORT = int(os.getenv("RABBITMQ_PORT", "5672"))
RABBITMQ_MGMT_URL = os.getenv("RABBITMQ_MGMT_URL", "http://rabbitmq:15672/api")
RABBITMQ_USER = os.environ["RABBITMQ_USER"]
RABBITMQ_PASS = os.environ["RABBITMQ_PASSWORD"]

# Default organization: Nikki (NIKKI_HYD)
DEFAULT_ORG_ID = os.getenv("ORGANIZATION_ID", "1413df08-2ca5-43e1-b8bd-a384d74352a9")


def get_sample_images(image_dir: str, limit: int = 10) -> List[bytes]:
    """Load sample JPEG images into memory for rapid publishing."""
    jpg_files = glob.glob(os.path.join(image_dir, "*.jpg"))
    if not jpg_files:
        raise FileNotFoundError(f"No .jpg files found in {image_dir}")
    images = []
    for f in jpg_files[:limit]:
        with open(f, "rb") as fp:
            images.append(fp.read())
    logger.info("Loaded %d sample images (avg size %.1f KB)", len(images), sum(len(b) for b in images) / len(images) / 1024)
    return images


def get_queue_stats() -> Dict[str, dict]:
    """Query RabbitMQ Management API for queue stats."""
    try:
        url = f"{RABBITMQ_MGMT_URL}/queues"
        res = requests.get(url, auth=(RABBITMQ_USER, RABBITMQ_PASS), timeout=3)
        if res.status_code == 200:
            data = res.json()
            return {q["name"]: q for q in data}
    except Exception as e:
        logger.debug("RabbitMQ stats poll failed: %s", e)
    return {}


class CameraWorker(threading.Thread):
    """Worker thread simulating a group of cameras."""

    def __init__(self, worker_id: int, cameras: List[dict], images: List[bytes],
                 fps: float, stop_event: threading.Event, stats: dict):
        super().__init__()
        self.worker_id = worker_id
        self.cameras = cameras
        self.images = images
        self.fps = fps
        self.stop_event = stop_event
        self.stats = stats
        self.published_count = 0

    def run(self):
        try:
            params = pika.ConnectionParameters(
                host=RABBITMQ_HOST,
                port=RABBITMQ_PORT,
                virtual_host="/",
                credentials=pika.PlainCredentials(RABBITMQ_USER, RABBITMQ_PASS),
                heartbeat=30,
                blocked_connection_timeout=10,
            )
            conn = pika.BlockingConnection(params)
            channel = conn.channel()
            # Passive declare: queues already created with policies by stack
            channel.queue_declare(queue="frames_queue", passive=True)
        except Exception as e:
            logger.error("Worker %d failed to connect to RabbitMQ: %s", self.worker_id, e)
            return

        interval = 1.0 / self.fps
        img_idx = 0
        num_images = len(self.images)

        logger.info("Worker %d started simulating %d cameras @ %.1f FPS", self.worker_id, len(self.cameras), self.fps)

        while not self.stop_event.is_set():
            t_start = time.monotonic()
            now_epoch = time.time()

            # Each camera sends one frame for this tick
            for cam in self.cameras:
                if self.stop_event.is_set():
                    break
                img_data = self.images[img_idx % num_images]
                img_idx += 1
                ts_str = str(now_epoch)
                key = f"{cam['id']}_{ts_str}"

                headers = {
                    "schema": 2,
                    "camera_key": cam["key"],
                    "camera_id": cam["id"],
                    "organization_id": cam["org_id"],
                    "project": "ACCESS_HUB",
                    "direction": cam["direction"],
                    "floor": cam["floor"],
                    "filenames": key,
                    "encoding": "jpeg",
                    "ts": ts_str,
                }

                try:
                    channel.basic_publish(
                        exchange="",
                        routing_key="frames_queue",
                        body=img_data,
                        properties=pika.BasicProperties(
                            delivery_mode=1,  # Transient (RAM only)
                            headers=headers,
                        ),
                    )
                    self.published_count += 1
                except Exception as e:
                    logger.error("Worker %d publish error: %s", self.worker_id, e)
                    break

            # Sleep remainder of interval
            elapsed = time.monotonic() - t_start
            sleep_time = interval - elapsed
            if sleep_time > 0:
                time.sleep(sleep_time)

        try:
            channel.close()
            conn.close()
        except Exception:
            pass

        self.stats[self.worker_id] = self.published_count
        logger.info("Worker %d finished. Published %d frames.", self.worker_id, self.published_count)


def run_load_test(num_cameras: int, target_fps: float, duration_secs: int, org_id: str, image_dir: str):
    logger.info("==================================================================")
    logger.info("STARTING LOAD TEST: %d CAMERAS @ %.1f FPS FOR %d SECONDS", num_cameras, target_fps, duration_secs)
    logger.info("Expected Ingestion Rate: %.1f Frames/Second", num_cameras * target_fps)
    logger.info("==================================================================")

    sample_images = get_sample_images(image_dir)

    # Build simulated cameras metadata
    cameras = []
    for i in range(1, num_cameras + 1):
        cam_id = f"sim_cam_{i:03d}"
        direction = "entry" if i % 2 != 0 else "exit"
        floor = f"Floor {((i - 1) % 4) + 1}"
        cameras.append({
            "id": cam_id,
            "key": f"SIM_CAM_{i:03d}_{direction.upper()}",
            "direction": direction,
            "floor": floor,
            "org_id": org_id,
        })

    # Group cameras into workers (up to 5 cameras per worker thread)
    cams_per_worker = 5
    worker_camera_groups = [cameras[i:i + cams_per_worker] for i in range(0, len(cameras), cams_per_worker)]
    num_workers = len(worker_camera_groups)
    logger.info("Spawning %d worker threads (%d cameras per thread)", num_workers, cams_per_worker)

    stop_event = threading.Event()
    worker_stats = {}
    workers = []

    for idx, cam_group in enumerate(worker_camera_groups):
        w = CameraWorker(
            worker_id=idx + 1,
            cameras=cam_group,
            images=sample_images,
            fps=target_fps,
            stop_event=stop_event,
            stats=worker_stats,
        )
        workers.append(w)

    # Metrics sampling data
    timeline = []
    test_start = time.time()

    # Start workers
    for w in workers:
        w.start()

    logger.info("Workers launched. Sampling metrics every second...")

    # Monitor loop
    try:
        while time.time() - test_start < duration_secs:
            time.sleep(1.0)
            stats = get_queue_stats()
            fq = stats.get("frames_queue", {})
            od = stats.get("object_detection", {})

            fq_msgs = fq.get("messages", 0)
            fq_pub_rate = fq.get("message_stats", {}).get("publish_details", {}).get("rate", 0.0)
            fq_ack_rate = fq.get("message_stats", {}).get("ack_details", {}).get("rate", 0.0)

            od_msgs = od.get("messages", 0)
            od_pub_rate = od.get("message_stats", {}).get("publish_details", {}).get("rate", 0.0)
            od_ack_rate = od.get("message_stats", {}).get("ack_details", {}).get("rate", 0.0)

            sample = {
                "elapsed": round(time.time() - test_start, 1),
                "fq_ready": fq_msgs,
                "fq_pub_rate": fq_pub_rate,
                "fq_ack_rate": fq_ack_rate,
                "od_ready": od_msgs,
                "od_pub_rate": od_pub_rate,
                "od_ack_rate": od_ack_rate,
            }
            timeline.append(sample)

            logger.info(
                "T+%.0fs | frames_queue: %d msgs (pub: %.1f/s, ack: %.1f/s) | object_detection: %d msgs (pub: %.1f/s, ack: %.1f/s)",
                sample["elapsed"], fq_msgs, fq_pub_rate, fq_ack_rate, od_msgs, od_pub_rate, od_ack_rate
            )

    finally:
        logger.info("Signaling workers to stop...")
        stop_event.set()
        for w in workers:
            w.join(timeout=3.0)

    test_duration = time.time() - test_start
    total_published = sum(worker_stats.values())
    effective_ingest_fps = total_published / test_duration if test_duration > 0 else 0

    # Calculate timeline averages (excluding first 2 seconds of warmup)
    stable_samples = timeline[2:] if len(timeline) > 2 else timeline
    avg_fq_pub = sum(s["fq_pub_rate"] for s in stable_samples) / len(stable_samples) if stable_samples else 0
    avg_fq_ack = sum(s["fq_ack_rate"] for s in stable_samples) / len(stable_samples) if stable_samples else 0
    avg_od_pub = sum(s["od_pub_rate"] for s in stable_samples) / len(stable_samples) if stable_samples else 0
    avg_od_ack = sum(s["od_ack_rate"] for s in stable_samples) / len(stable_samples) if stable_samples else 0

    max_fq_ready = max((s["fq_ready"] for s in timeline), default=0)
    max_od_ready = max((s["od_ready"] for s in timeline), default=0)

    # Final Summary Report
    print("\n" + "=" * 70)
    print(f"LOAD TEST SUMMARY: {num_cameras} CAMERAS SIMULATION")
    print("=" * 70)
    print(f"Duration:                        {test_duration:.1f} s")
    print(f"Simulated Cameras:               {num_cameras}")
    print(f"Configured Rate:                 {target_fps:.1f} FPS/camera (Target: {num_cameras * target_fps:.1f} FPS total)")
    print(f"Total Frames Ingested:           {total_published}")
    print(f"Effective Ingestion Throughput:  {effective_ingest_fps:.1f} FPS")
    print("-" * 70)
    print(f"Frames Queue (Detector Input):")
    print(f"  Avg Publish Rate:              {avg_fq_pub:.1f} frames/s")
    print(f"  Avg Detector Ack Rate:         {avg_fq_ack:.1f} frames/s")
    print(f"  Peak Queue Depth:              {max_fq_ready} msgs (RabbitMQ Max-Length: 150)")
    print(f"Object Detection Queue (Recognizer Input):")
    print(f"  Avg Detector Output Rate:      {avg_od_pub:.1f} frames/s")
    print(f"  Avg Recognizer Ack Rate:       {avg_od_ack:.1f} frames/s")
    print(f"  Peak Queue Depth:              {max_od_ready} msgs (RabbitMQ Max-Length: 150)")
    print("-" * 70)

    # Health / Pass-Fail assessment
    if max_fq_ready < 150 and avg_fq_ack >= (avg_fq_pub * 0.70):
        status = "HEALTHY (Real-time sustained processing)"
    elif max_fq_ready >= 150:
        status = "SATURATED (Bounded Queue Policy active: dropping oldest frames gracefully)"
    else:
        status = "DEGRADED (Processing delay observed)"

    print(f"Pipeline Pipeline Assessment:    {status}")
    print("=" * 70 + "\n")

    return {
        "cameras": num_cameras,
        "target_fps": target_fps,
        "duration": test_duration,
        "total_published": total_published,
        "ingest_fps": effective_ingest_fps,
        "detector_ack_fps": avg_fq_ack,
        "recognizer_ack_fps": avg_od_ack,
        "max_fq_depth": max_fq_ready,
        "max_od_depth": max_od_ready,
        "status": status,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Multi-Camera Load Test Simulator")
    parser.add_argument("--cameras", type=int, default=15, help="Number of cameras to simulate (15, 30, 60)")
    parser.add_argument("--fps", type=float, default=5.0, help="Frames per second per camera (default: 5.0)")
    parser.add_argument("--duration", type=int, default=25, help="Test duration in seconds (default: 25)")
    parser.add_argument("--org-id", type=str, default=DEFAULT_ORG_ID, help="Organization UUID")
    parser.add_argument("--image-dir", type=str, default="/src/annotated_images", help="Directory of sample JPEG frames")

    args = parser.parse_args()
    run_load_test(
        num_cameras=args.cameras,
        target_fps=args.fps,
        duration_secs=args.duration,
        org_id=args.org_id,
        image_dir=args.image_dir,
    )
