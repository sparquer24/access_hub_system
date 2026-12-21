#!/usr/bin/env python3
"""
Performance snapshot of the running Access Hub stack. Standard library only.

  python tools/perf_snapshot.py                 one snapshot, printed as a table
  python tools/perf_snapshot.py --watch 5       repeat every 5 s (Ctrl+C to stop)
  python tools/perf_snapshot.py --label before --json-out perf_before.json

What it reads
  * docker stats           CPU % and RAM per container (+ totals)
  * RabbitMQ management    queue depth, publish/ack rates, and the AGE of the frame at the head of
                           each frame queue (from its `ts` header). This is the real delay: a frame
                           that is N seconds old at the head of the queue is N seconds late.
  * Redis `perf:*` keys    per-stage, per-camera numbers written by the pipeline (queue wait,
                           inference ms, dropped frames), see face-recognizer/core/stage_metrics.py

Peeking at the head frame uses RabbitMQ's "get with requeue", which leaves the message in place.
Use --no-peek to skip it. Nothing here writes to the pipeline.
"""
import argparse
import base64
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def _env(name, default=None):
    """From the environment, else from the project's .env (next to docker-compose.yml)."""
    if os.environ.get(name):
        return os.environ[name]
    env_file = REPO_ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            key, sep, value = line.partition("=")
            if sep and key.strip() == name:
                val = value.strip()
                if val:
                    return val
    if default is not None:
        return default
    sys.exit(f"{name} is not set (environment or .env)")


RABBIT = f"http://localhost:{_env('RABBITMQ_UI_HOST_PORT', '15672')}/api"
RABBIT_AUTH = "Basic " + base64.b64encode(
    f"{_env('RABBITMQ_USER')}:{_env('RABBITMQ_PASSWORD')}".encode()).decode()
FRAME_QUEUES = ("frames_queue", "object_detection")


def _is_frame_queue(name):
    """frames_queue, object_detection, and with RECOGNIZER_SHARDS=N its object_detection_0 ... queues."""
    return name in FRAME_QUEUES or (name.startswith("object_detection_") and name[17:].isdigit())
REDIS_DB = "2"


def _rabbit(path, data=None, timeout=5):
    req = urllib.request.Request(
        RABBIT + path,
        data=json.dumps(data).encode() if data is not None else None,
        method="POST" if data is not None else "GET",
        headers={"Authorization": RABBIT_AUTH, "content-type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


def queue_stats(peek=True):
    out = []
    try:
        queues = _rabbit("/queues")
    except Exception as e:
        return [{"error": f"RabbitMQ unreachable: {e}"}]
    for q in queues:
        if not _is_frame_queue(q["name"]):
            continue
        stats = q.get("message_stats", {})
        row = {
            "queue": q["name"],
            "ready": q.get("messages_ready", 0),
            "unacked": q.get("messages_unacknowledged", 0),
            "in_per_s": round(stats.get("publish_details", {}).get("rate", 0.0), 1),
            "ack_per_s": round(stats.get("ack_details", {}).get("rate", 0.0), 1),
            "policy": q.get("policy"),
            "head_age_s": None,
        }
        if peek and row["ready"]:
            try:
                msgs = _rabbit(f"/queues/%2F/{q['name']}/get",
                               {"count": 1, "ackmode": "ack_requeue_true", "encoding": "base64", "truncate": 1})
                ts = (msgs[0]["properties"].get("headers") or {}).get("ts") if msgs else None
                if ts:
                    row["head_age_s"] = round(time.time() - float(ts), 2)
            except Exception:
                pass
        out.append(row)
    return out


def _to_mib(text):
    """'374.8MiB' -> 374.8, '1.074GiB' -> 1099.8"""
    text = text.strip()
    number = float("".join(c for c in text if c.isdigit() or c == "."))
    unit = "".join(c for c in text if c.isalpha())
    factor = {"B": 1 / 1048576, "KiB": 1 / 1024, "kB": 1 / 1024, "MiB": 1, "MB": 1, "GiB": 1024, "GB": 1024}.get(unit, 1)
    return number * factor


def container_stats():
    try:
        raw = subprocess.run(
            ["docker", "stats", "--no-stream", "--format", "{{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}"],
            capture_output=True, text=True, timeout=60, check=True).stdout
    except Exception as e:
        return [{"error": f"docker stats failed: {e}"}]
    rows = []
    for line in raw.strip().splitlines():
        name, cpu, mem = line.split("\t")
        try:
            rows.append({"container": name, "cpu_pct": float(cpu.rstrip("%")), "ram_mib": round(_to_mib(mem.split("/")[0]), 1)})
        except Exception:
            continue
    return sorted(rows, key=lambda r: -r["cpu_pct"])


def _redis(*args):
    return subprocess.run(["docker", "compose", "exec", "-T", "redis", "redis-cli", "-n", REDIS_DB, *args],
                          cwd=REPO_ROOT, capture_output=True, text=True, timeout=15).stdout


def stage_metrics():
    """perf:<stage>:<camera> hashes -> list of dicts."""
    try:
        keys = [k for k in _redis("--scan", "--pattern", "perf:*").split() if k]
    except Exception as e:
        return [{"error": f"redis unreachable: {e}"}]
    rows = []
    for key in sorted(keys):
        parts = _redis("HGETALL", key).split("\n")
        data = dict(zip(parts[0::2], parts[1::2]))
        _, stage, camera = (key.split(":", 2) + ["", ""])[:3]
        data.update(stage=stage, camera=camera[:8])
        rows.append(data)
    return rows


def _table(rows, cols):
    if not rows:
        return "  (none)"
    if "error" in rows[0]:
        return "  " + rows[0]["error"]
    widths = [max(len(c), *(len(str(r.get(c, ""))) for r in rows)) for c in cols]
    line = "  " + "  ".join(c.ljust(w) for c, w in zip(cols, widths))
    body = ["  " + "  ".join(str(r.get(c, "")).ljust(w) for c, w in zip(cols, widths)) for r in rows]
    return "\n".join([line, "  " + "  ".join("-" * w for w in widths), *body])


def snapshot(label, peek):
    containers = container_stats()
    ok = [c for c in containers if "error" not in c]
    snap = {
        "label": label,
        "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "queues": queue_stats(peek),
        "containers": containers,
        "totals": {"cpu_pct": round(sum(c["cpu_pct"] for c in ok), 1), "ram_mib": round(sum(c["ram_mib"] for c in ok), 1)},
        "stages": stage_metrics(),
    }
    return snap


def render(snap):
    print(f"\n=== {snap['label']}  {snap['time']} ===")
    print("Queues (head_age_s = how late the next frame to be processed already is)")
    print(_table(snap["queues"], ["queue", "ready", "unacked", "in_per_s", "ack_per_s", "head_age_s", "policy"]))
    print("Containers")
    print(_table(snap["containers"], ["container", "cpu_pct", "ram_mib"]))
    print(f"  TOTAL cpu_pct={snap['totals']['cpu_pct']}  ram_mib={snap['totals']['ram_mib']}")
    print("Stages (per camera)")
    print(_table(snap["stages"], ["stage", "camera", "frames", "wait_ms_avg", "wait_ms_max", "infer_ms_avg",
                                   "dropped_stale", "dropped_superseded", "dropped_unscheduled", "age_ms_avg"]))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--watch", type=float, default=0, help="repeat every N seconds")
    ap.add_argument("--label", default="snapshot")
    ap.add_argument("--json-out", help="append each snapshot as one JSON line to this file")
    ap.add_argument("--no-peek", action="store_true", help="do not read the head frame of the queues")
    args = ap.parse_args()
    try:
        while True:
            snap = snapshot(args.label, not args.no_peek)
            render(snap)
            if args.json_out:
                with open(args.json_out, "a", encoding="utf-8") as f:
                    f.write(json.dumps(snap) + "\n")
            if not args.watch:
                break
            time.sleep(args.watch)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    sys.exit(main())
