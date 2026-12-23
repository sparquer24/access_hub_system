# 7. Performance and scalability

**Target environment (from the audit brief):** 1080p cameras, 5 frames per second processed, 10 cameras per server, 5-15 people per camera, CPU-only ONNX inference, several organizations, running continuously.

**Verdict:** the backend, database and recognizer have plenty of headroom. **Person and face detection on CPU is the bottleneck by a wide margin.** As measured, one server processes about 4 frames per second in total. The target is about 50 per second (10 cameras × 5 fps). It can't be reached on CPU with the current detector without a faster detection model or a GPU.

## 7.1 How it was measured

- The rules for this audit forbid load tests on the running system, so **no controlled benchmark was run.** All figures are passive observations of the live server on 2026-12-23 between 09:30 and 12:25 UTC.
- **Host:** "Kiri" Docker engine, 20 logical CPUs, 16 GB RAM, CPU mode (`docker-compose.cpu.yml`).
- **Workload:** 4 camera feeds (2 physical cameras registered twice on purpose as a load-balancing test, see REC-03), mostly empty scenes, motion gate on.
- **Sources:** `docker stats` (3 samples, 8 s apart), the recognizer's `[STATS]` lines (98 one-minute windows), the camera manager's "Effective FPS" lines, RabbitMQ queue depths.

## 7.2 Measurements

| Component | CPU (3 samples) | Memory | Notes |
|---|---|---|---|
| object_detector × 2 | 395-790% total (≈ 5.3 cores average) | 430-530 MB each | `TORCH_THREADS` 4 each, `DETECT_IMGSZ` 640, no per-frame timing in its log |
| camera_manager | 45-136% | 473 MB | RTSP decode of 4 main (1080p) streams |
| face_recognizer | 4-25% | 339 MB | 1 replica (`RECOGNIZER_SHARDS` 1) |
| backend | < 1% | 518 MB | gunicorn, threads |
| PostgreSQL | < 1% | 106 MB | database 31 MB |
| Qdrant / qdrant-api | < 1% | 380 / 162 MB | 14 vectors in total |
| RabbitMQ / Redis | ≈ 1% | 175 / 16 MB | |

| Throughput and latency | Value |
|---|---|
| Frames published per camera feed | 0.95 per second (motion gate keepalive; up to `MAX_FPS` 8 on motion) |
| Frames recognized, all feeds | 3.8 per second (22,144 in 98 min) |
| Detector cost | ≈ 1.3 CPU-seconds per frame (5.3 cores ÷ 3.8 fps). *May include idle thread spin; needs a controlled benchmark.* |
| Face alignment | 19-26 ms per frame |
| Embedding (ArcFace ONNX, CPU) | ≈ 311 ms per embedding call |
| Vector search (qdrant-api) | ≈ 25 ms |
| Recognizer frame overhead | 5-8 ms |
| Queue backlog | `frames_queue` 2, `object_detection` 0. The policy drops anything older than 1.5 s, so latency stays low under load, at the price of dropped frames. |

## 7.3 Capacity against the target

| Item | Target | Today (measured or derived) | Gap |
|---|---|---|---|
| Frames per second, per server | 50 (10 × 5) | ≈ 4 sustained on about 5 detector cores | ≈ 12× |
| Detector CPU at the target | — | ≈ 65 cores at 1.3 CPU-s per frame | Not feasible on one CPU server |
| Embeddings per second | 5-15 people × 10 cameras, but each person only until their track is confirmed (`RECOGNIZED_SKIP_SECONDS` 3) | ≈ 3 per second per recognizer at 311 ms each | Needs 2-4 recognizer shards in busy periods |
| Database / backend | — | < 1% CPU | Not a constraint |

### PERF-01 (P1): Detection cost makes the 10-camera, 5-fps target unreachable on CPU

- **Options, cheapest first:**
  1. Keep the motion gate on for non-door cameras (already on).
  2. Lower `MAX_FPS` on cameras without door lines (2-3 fps is enough for a sighting).
  3. Use the substream (`subtype=1`, typically 640×360) for detection on wide cameras. Detection resizes to 640 anyway, which saves decode CPU in the camera manager. Keep the main stream only where faces are small.
  4. Replace the PyTorch face detector with an ONNX detector such as SCRFD-2.5G or YuNet, which is a few times cheaper on CPU. This must be validated on this site's footage first; a 2026-12-07 trial of OpenVINO on the current model was slower.
  5. Add a GPU: the pipeline already supports it (`USE_GPU`, `DETECTOR_USE_GPU`).
- **Next step:** benchmark each option offline on recorded clips, not on the live server, measuring CPU seconds per frame and recognition rate.

### PERF-02 (P3): Duplicate processing of shared cameras
REC-03: two organizations process the same streams, doubling the detection cost. This is the intended load-test setup; it means the figures above already reflect 4 feeds' worth of work from 2 cameras.

### PERF-03 (P2): No per-stage latency metrics in the UI or logs of the detector
The detector logs no timing, and the camera page doesn't show "processed frames per second" or "faces per second" per camera. Operators can't see when the pipeline falls behind (frames silently dropped by the 1.5 s TTL).

## 7.4 Recovery after failures (code review plus logs)

| Failure | Behaviour | Evidence |
|---|---|---|
| Container crash | All long-running services `restart: unless-stopped` (14 of 15; the one-shot `rabbitmq_policies` is `"no"`) | `docker-compose.yml` |
| Hung detector or recognizer | Watchdog exits after 90 s without progress (`DETECT_STALL_SECONDS`, `RECOGNIZE_STALL_SECONDS`), then Docker restarts it | `object-detector/config.py` line 47, `face-recognizer/config.py` line 104 |
| Camera stream lost | Reconnects; `stream_lost` and `reconnect_attempt` logged (54 of each in 24 h on 4 feeds); down alert after `CAMERA_DOWN_ALERT_MINUTES`, recovery notice when back | `camera_logs`; `services/camera_health_service.py` |
| Backend restart | Pending door crossings are finalized by the background finalizer when it restarts; camera-down alert state comes from camera logs, so it is neither repeated nor lost | `entrance_service.py`, `camera_health_service.py` |
| Backlog after an outage | Frames older than 1.5 s are dropped by RabbitMQ; older footage is never processed. Door crossings with delay > 300 s go to review. Label events have no such guard, and out-of-order events can zero `work_hours` (ATT-04). | `rabbitmq_policies`; `entrance_service._finalize` |
