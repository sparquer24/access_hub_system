#!/usr/bin/env python3
"""
Simulated cameras for scale tests: publishes real camera JPEGs to `frames_queue` exactly like the
frame extractor does (schema-2 headers), so frames go through REAL detection and recognition.

Differences from face_recognition_mastercode/load_test_cameras.py, whose frames were never detected:
  * project = AMS (that script sent "ACCESS_HUB", which the detector acks without running YOLO)
  * direction = NONE, so the recognizer matches faces but never records attendance
  * camera ids are "loadtest-<n>" (not in the cameras table; no events, no previews)

What it does NOT simulate: RTSP decoding in camera_manager (~0.2-0.4 core per 1080p camera,
measured separately on real cameras).

Run inside the compose network (needs pika), e.g.:
  docker run --rm --network accesshub_net -v "<repo>/tools:/tools" -v "<frames dir>:/frames" \
      access_hub_full_software-object_detector python /tools/load_test.py --cameras 3 --duration 90
"""
import argparse
import glob
import os
import threading
import time

import pika


def publisher(cams, images, fps, stop, counts, host):
    conn = pika.BlockingConnection(pika.ConnectionParameters(
        host=host, heartbeat=30,
        credentials=pika.PlainCredentials(os.environ["RABBITMQ_USER"], os.environ["RABBITMQ_PASSWORD"])))
    ch = conn.channel()
    interval, i = 1.0 / fps, 0
    # Spread cameras across the interval like independent streams instead of one burst
    next_due = {c: time.monotonic() + n * interval / max(1, len(cams)) for n, c in enumerate(cams)}
    while not stop.is_set():
        cam = min(next_due, key=next_due.get)
        delay = next_due[cam] - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        ts = str(time.time())
        ch.basic_publish("", "frames_queue", images[i % len(images)], pika.BasicProperties(
            delivery_mode=1,
            headers={"schema": 2, "camera_key": cam, "camera_id": cam, "organization_id": "",
                     "project": "AMS", "direction": "NONE", "floor": "", "recognition": 1,
                     "filenames": f"{cam}_{ts}", "encoding": "jpeg", "ts": ts}))
        i += 1
        counts[cam] = counts.get(cam, 0) + 1
        next_due[cam] += interval
    conn.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cameras", type=int, required=True)
    ap.add_argument("--fps", type=float, default=5.0)
    ap.add_argument("--duration", type=int, default=90)
    ap.add_argument("--frames", default="/frames")
    ap.add_argument("--host", default=os.getenv("RABBITMQ_HOST", "rabbitmq"))
    ap.add_argument("--per-thread", type=int, default=5, help="cameras per publishing thread")
    args = ap.parse_args()

    images = [open(p, "rb").read() for p in sorted(glob.glob(os.path.join(args.frames, "*.jpg")))]
    cams = [f"loadtest-{n:02d}" for n in range(1, args.cameras + 1)]
    stop, counts, threads = threading.Event(), {}, []
    for start in range(0, len(cams), args.per_thread):
        t = threading.Thread(target=publisher, daemon=True,
                             args=(cams[start:start + args.per_thread], images, args.fps, stop, counts, args.host))
        t.start()
        threads.append(t)
    print(f"publishing {len(cams)} cameras x {args.fps} fps = {len(cams) * args.fps:.0f} fps "
          f"for {args.duration}s ({len(images)} real frames, avg {sum(map(len, images)) / len(images) / 1024:.0f} KB)", flush=True)
    time.sleep(args.duration)
    stop.set()
    for t in threads:
        t.join(timeout=5)
    total = sum(counts.values())
    print(f"published {total} frames = {total / args.duration:.1f} fps", flush=True)


if __name__ == "__main__":
    main()
