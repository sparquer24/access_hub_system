#!/usr/bin/env python3
"""
Scale test: total cameras 2 -> 5 -> 10 -> 15 (real cameras + simulated ones from tools/load_test.py).

  python tools/scale_test.py --frames <dir of real camera JPEGs> --real-cameras 2 --steps 2,5,10,15

For each step: start the simulated cameras, wait --warmup seconds, then measure over --window seconds:
  * per camera: frames detected/s and recognized/s, frames dropped as stale / superseded, frame age
  * queue depth and head-frame age
  * CPU % and RAM per container (docker stats, averaged over samples taken during the window)
Results are printed as a table and appended as JSON lines to --json-out.
Standard library only; needs the stack running and the detector image built (it runs load_test.py).
"""
import argparse
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import perf_snapshot as ps  # noqa: E402

PIPELINE = ("object_detector", "face_recognizer", "camera_manager", "camera-manager", "rabbitmq", "redis", "qdrant",
            "access_hub-qdrant_api-1", "backend", "accesshub-db")
LOAD_IMAGE = "access_hub_full_software-object_detector"


def stage_counters():
    """{(stage, camera_full): {field: float}} from Redis perf:* hashes."""
    out = {}
    for key in [k for k in ps._redis("--scan", "--pattern", "perf:*").split() if k]:
        parts = ps._redis("HGETALL", key).split("\n")
        data = {}
        for k, v in zip(parts[0::2], parts[1::2]):
            try:
                data[k] = float(v)
            except ValueError:
                pass
        _, stage, camera = key.split(":", 2)
        out[(stage, camera)] = data
    return out


def container_sample():
    return {c["container"]: c for c in ps.container_stats() if "error" not in c}


def short(name):
    return "face_recognizer" if "face_recognizer" in name else name


def measure(window, samples=4):
    before = stage_counters()
    t0 = time.time()
    stats, queues = [], []
    for _ in range(samples):
        stats.append(container_sample())
        queues.append(ps.queue_stats(peek=True))
        time.sleep(max(0.0, window / samples - 3))
    elapsed = time.time() - t0
    after = stage_counters()

    cams = {}
    for (stage, cam), a in after.items():
        b = before.get((stage, cam), {})
        d = lambda f: a.get(f, 0.0) - b.get(f, 0.0)
        row = cams.setdefault(cam, {})
        row[f"{stage}_fps"] = round(d("frames") / elapsed, 2)
        row[f"{stage}_stale"] = int(d("dropped_stale"))
        row[f"{stage}_superseded"] = int(d("dropped_superseded"))
        if stage == "recognizer" and "age_ms_avg" in a:
            row["e2e_age_ms"] = a["age_ms_avg"]
        if stage == "detector" and "wait_ms_avg" in a:
            row["det_wait_ms"] = a["wait_ms_avg"]
            row["det_infer_ms"] = a.get("infer_ms_avg")

    names = {n for s in stats for n in s}
    containers = {}
    for n in names:
        if not any(p in n for p in PIPELINE):
            continue
        cpu = [s[n]["cpu_pct"] for s in stats if n in s]
        ram = [s[n]["ram_mib"] for s in stats if n in s]
        containers[short(n)] = {"cpu_pct": round(sum(cpu) / len(cpu), 1), "ram_mib": round(max(ram), 1)}
    fq = [q for qs in queues for q in qs if q.get("queue") == "frames_queue"]
    return {
        "window_s": round(elapsed, 1),
        "cameras": cams,
        "containers": containers,
        "total_cpu_pct": round(sum(c["cpu_pct"] for c in containers.values()), 1),
        "total_ram_mib": round(sum(c["ram_mib"] for c in containers.values()), 1),
        "frames_queue_ready_max": max((q["ready"] for q in fq), default=None),
        "frames_queue_head_age_max_s": max((q["head_age_s"] or 0 for q in fq), default=None),
    }


def run_step(total, args):
    sim = max(0, total - args.real_cameras)
    proc = None
    if sim:
        cmd = ["docker", "run", "--rm", "--network", "accesshub_net",
               "-v", f"{os.path.dirname(os.path.abspath(__file__))}:/tools", "-v", f"{args.frames}:/frames",
               LOAD_IMAGE, "python", "/tools/load_test.py", "--cameras", str(sim),
               "--duration", str(args.warmup + args.window + 15)]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                env={**os.environ, "MSYS_NO_PATHCONV": "1"})
    time.sleep(args.warmup)
    result = measure(args.window)
    result.update(step_total_cameras=total, simulated=sim, real=args.real_cameras)
    if proc:
        out, _ = proc.communicate(timeout=args.warmup + args.window + 120)
        result["publisher"] = out.strip().splitlines()[-2:] if out else []
    return result


def render(r):
    cams = r["cameras"]
    real = {c: v for c, v in cams.items() if not c.startswith("loadtest-")}
    sim = {c: v for c, v in cams.items() if c.startswith("loadtest-")}

    def avg(rows, key):
        vals = [v[key] for v in rows.values() if v.get(key) is not None]
        return round(sum(vals) / len(vals), 1) if vals else None

    allc = {c: v for c, v in cams.items() if v.get("detector_fps") or v.get("recognizer_fps")}
    det = [v.get("detector_fps", 0) for v in allc.values()]
    print(f"\n### {r['step_total_cameras']} cameras ({r['real']} real + {r['simulated']} simulated), window {r['window_s']} s")
    print(f"detected fps per camera: avg {avg(allc, 'detector_fps')}, min {min(det, default=0)}, max {max(det, default=0)}"
          f"  | total detected fps {round(sum(det), 1)}")
    print(f"recognized fps per camera: avg {avg(allc, 'recognizer_fps')} | e2e frame age avg {avg(allc, 'e2e_age_ms')} ms"
          f" | detector wait {avg(allc, 'det_wait_ms')} ms, inference {avg(allc, 'det_infer_ms')} ms")
    print(f"dropped in window: stale {sum(v.get('detector_stale', 0) + v.get('recognizer_stale', 0) for v in cams.values())},"
          f" superseded {sum(v.get('detector_superseded', 0) for v in cams.values())}"
          f" | frames_queue max ready {r['frames_queue_ready_max']}, max head age {r['frames_queue_head_age_max_s']} s")
    print(f"real cameras: {real}")
    print("container        cpu_pct  ram_mib")
    for n, c in sorted(r["containers"].items(), key=lambda x: -x[1]["cpu_pct"]):
        print(f"{n:<26} {c['cpu_pct']:>7} {c['ram_mib']:>8}")
    print(f"{'TOTAL':<26} {r['total_cpu_pct']:>7} {r['total_ram_mib']:>8}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--frames", required=True, help="host dir of real camera JPEGs (absolute path)")
    ap.add_argument("--real-cameras", type=int, default=2)
    ap.add_argument("--steps", default="2,5,10,15")
    ap.add_argument("--warmup", type=int, default=25)
    ap.add_argument("--window", type=int, default=40)
    ap.add_argument("--cooldown", type=int, default=15)
    ap.add_argument("--json-out")
    args = ap.parse_args()
    for total in [int(s) for s in args.steps.split(",")]:
        r = run_step(total, args)
        render(r)
        if args.json_out:
            with open(args.json_out, "a", encoding="utf-8") as f:
                f.write(json.dumps(r) + "\n")
        time.sleep(args.cooldown)


if __name__ == "__main__":
    main()
