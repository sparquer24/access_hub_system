#!/usr/bin/env bash
# Read-only resource report for the machine running Access Hub: CPU, memory, swap, disk,
# OOM kills, per-container use, restarts, container log sizes and the camera pipeline's
# own numbers. Changes nothing (other apps on the host included) and prints no secrets.
#
#   bash tools/resource_check.sh > resource-report.txt
#
# Run it twice, some hours apart (or before and after the "need to restart" moment):
# what grows between the two reports is the problem.
set -u
cd "$(dirname "$0")/.." || exit 1

section() { printf '\n===== %s =====\n' "$1"; }
have() { command -v "$1" >/dev/null 2>&1; }

section "host"
date -u '+%Y-%m-%d %H:%M:%S UTC'
hostname
uptime
echo "CPUs: $(nproc)  $(grep -m1 'model name' /proc/cpuinfo | cut -d: -f2- | sed 's/^ *//')"
if have nvidia-smi; then nvidia-smi --query-gpu=name,memory.used,memory.total,utilization.gpu --format=csv; else echo "GPU: none (no nvidia-smi)"; fi

section "memory (MB)"
free -m
grep -E '^(MemTotal|MemAvailable|Cached|AnonPages|SwapTotal|SwapFree|Dirty):' /proc/meminfo
echo "vm.swappiness=$(cat /proc/sys/vm/swappiness 2>/dev/null)"
# Pressure stall info: time tasks waited on memory / CPU / IO (avg10 avg60 avg300, in %)
for r in memory cpu io; do [ -r /proc/pressure/$r ] && echo "pressure $r: $(head -1 /proc/pressure/$r)"; done

section "disk"
df -h / /var/lib/docker 2>/dev/null | uniq
du -sh backups face_recognition_mastercode/annotated_images 2>/dev/null

section "out-of-memory kills (last 7 days)"
if journalctl -k --since "7 days ago" --no-pager -q 2>/dev/null | grep -iE 'out of memory|oom-kill|killed process' | tail -15; then :;
elif sudo -n journalctl -k --since "7 days ago" --no-pager -q 2>/dev/null | grep -iE 'out of memory|oom-kill|killed process' | tail -15; then :;
else echo "none found (or no permission: re-run with sudo to read the kernel log)"; fi

section "top processes by CPU"
ps -eo pid,pcpu,pmem,rss,etime,comm --sort=-pcpu | head -15
section "top processes by memory"
ps -eo pid,pcpu,pmem,rss,etime,comm --sort=-rss | head -15

if ! have docker; then echo; echo "docker not found"; exit 0; fi

section "containers"
docker ps -a --format 'table {{.Names}}\t{{.Status}}\t{{.Image}}'

section "container CPU / memory (one sample)"
docker stats --no-stream --format 'table {{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}\t{{.MemPerc}}\t{{.NetIO}}\t{{.PIDs}}'

section "restarts, OOM kills, memory caps, log settings"
for c in $(docker ps -aq); do
  docker inspect --format '{{.Name}} restarts={{.RestartCount}} oom_killed={{.State.OOMKilled}} started={{.State.StartedAt}} mem_cap={{.HostConfig.Memory}} log={{.HostConfig.LogConfig.Type}} {{.HostConfig.LogConfig.Config}}' "$c"
done

section "container log file sizes"
for c in $(docker ps -aq); do
  name=$(docker inspect --format '{{.Name}}' "$c")
  path=$(docker inspect --format '{{.LogPath}}' "$c")
  size=$(stat -c %s "$path" 2>/dev/null || sudo -n stat -c %s "$path" 2>/dev/null || echo "?")
  echo "$size $name"
done | sort -rn | awk '{ if ($1 == "?") print "   (needs sudo)", $2; else printf "%8.1f MB  %s\n", $1/1048576, $2 }'

section "docker disk use"
docker system df

section "pipeline settings (.env)"
if [ -f .env ]; then
  grep -E '^(MAX_FPS|DETECTOR_REPLICAS|DETECTOR_TORCH_THREADS|DETECTOR_USE_GPU|RECOGNIZER_USE_GPU|RECOGNIZER_ORT_THREADS|RECOGNIZER_REPLICAS|MOTION_GATE_ENABLED|PERSON_DETECTOR_ENABLED|DETECT_IMGSZ|CAMERA_DECODE_THREADS|FACE_MODEL_[A-Z_]+|[A-Z_]+_MEM_LIMIT|LOG_MAX_[A-Z]+)=' .env || echo "(none of the tuning keys set: compose defaults apply)"
else
  echo "no .env here"
fi

section "cameras (database)"
docker exec accesshub-db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Atc "select count(*) filter (where is_active) as active, count(*) as total from cameras where deleted_at is null"' 2>/dev/null \
  | awk -F'|' '{print "active cameras:", $1, " registered:", $2}' || echo "database not reachable"

section "pipeline numbers (Redis)"
# cam:state = per camera since it connected; perf:* = detector / recognizer per camera
if docker exec accesshub-redis redis-cli ping >/dev/null 2>&1; then
  for k in $(docker exec accesshub-redis redis-cli -n 2 --scan --pattern 'cam:state:*'); do
    docker exec accesshub-redis redis-cli -n 2 hgetall "$k" | paste - - | awk -v k="$k" '
      {v[$1]=$2} END { up = v["last_frame_at"] - v["connected_at"]; if (up < 1) up = 1;
        printf "%s %sx%s read %.1f fps, sent to detector %.1f fps (motion gate skipped %d%%)\n", substr(k, 11, 8),
          v["width"], v["height"], v["frames"]/up, v["published"]/up, (v["frames"] ? 100*v["motion_skipped"]/v["frames"] : 0) }'
  done
  for k in $(docker exec accesshub-redis redis-cli -n 2 --scan --pattern 'perf:*'); do
    echo "$k $(docker exec accesshub-redis redis-cli -n 2 hgetall "$k" | paste - - | grep -E '^(frames|infer_ms_avg|age_ms_avg|dropped_[a-z]+)\s' | tr '\t\n' '= ')"
  done
  docker exec accesshub-redis redis-cli info memory | grep -E '^used_memory_human'
else
  echo "Redis not reachable"
fi

section "queues (RabbitMQ)"
docker exec accesshub-rabbitmq rabbitmqctl list_queues -q name messages consumers memory 2>/dev/null || echo "RabbitMQ not reachable"
