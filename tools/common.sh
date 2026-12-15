# Shared helpers for the Linux scripts (start.sh, stop.sh, rebuild.sh, seed.sh, webcam.sh).
# Source it, don't run it. It moves into the project root.
cd "$(dirname "${BASH_SOURCE[0]}")/.." || exit 1

# Skips buildx's permission prompt for Dockerfiles in a subfolder of the build context
export BUILDX_BAKE_ENTITLEMENTS_FS=0

# read_env KEY: prints KEY's value from .env (last match; CR, quotes and comments stripped)
read_env() {
    [ -f .env ] || return 0
    local line value
    line=$(grep -E "^[[:space:]]*$1=" .env | tail -n 1)
    value=${line#*=}
    value=${value%$'\r'}
    value=${value%%[[:space:]]#*}
    value=${value%"${value##*[![:space:]]}"}
    value=${value#\"}; value=${value%\"}
    value=${value#\'}; value=${value%\'}
    printf '%s' "$value"
}

# ensure_docker: makes sure the Docker engine and the compose v2 plugin are usable.
ensure_docker() {
    if ! command -v docker >/dev/null 2>&1; then
        echo "[ERROR] docker is not installed."
        echo "        Install Docker Engine: https://docs.docker.com/engine/install/ubuntu/"
        return 1
    fi

    if ! docker info >/dev/null 2>&1; then
        if docker info 2>&1 | grep -qi "permission denied"; then
            echo "[ERROR] Your user is not allowed to use Docker (permission denied)."
            echo "        Fix it once with:  sudo usermod -aG docker \$USER"
            echo "        then log out and back in (or run: newgrp docker)."
            return 1
        fi
        if command -v systemctl >/dev/null 2>&1; then
            echo "Docker engine is not running - starting it (may ask for your sudo password)..."
            if [ "$(id -u)" -eq 0 ]; then systemctl start docker; else sudo systemctl start docker; fi
            local i
            for i in $(seq 1 30); do
                docker info >/dev/null 2>&1 && break
                sleep 2
            done
        fi
        if ! docker info >/dev/null 2>&1; then
            echo "[ERROR] The Docker engine is not running. Start it and try again:"
            echo "        sudo systemctl start docker"
            echo "        (Docker Desktop for Linux: systemctl --user start docker-desktop)"
            return 1
        fi
        echo "Docker engine is ready."
    fi

    if ! docker compose version >/dev/null 2>&1; then
        echo "[ERROR] The 'docker compose' plugin (Compose v2) is missing. Install it with:"
        echo "        sudo apt install docker-compose-plugin   (Docker's apt repository)"
        echo "        sudo apt install docker-compose-v2       (Ubuntu's docker.io package)"
        return 1
    fi

    # docker-compose.cpu.yml uses the !override tag (Compose 2.24.4+); older Ubuntu
    # packages ship an earlier Compose.
    local version
    version=$(docker compose version --short 2>/dev/null)
    version=${version#v}
    if ! printf '%s\n' 2.24.4 "$version" | sort -V -C; then
        echo "[ERROR] Docker Compose $version is too old; 2.24.4 or newer is needed."
        echo "        Install Docker from Docker's own apt repository:"
        echo "        https://docs.docker.com/engine/install/ubuntu/"
        return 1
    fi

    # The image builds use BuildKit features (COPY --chmod)
    if ! docker buildx version >/dev/null 2>&1; then
        echo "[ERROR] docker buildx is missing. Install it with:"
        echo "        sudo apt install docker-buildx-plugin   (Docker's apt repository)"
        echo "        sudo apt install docker-buildx          (Ubuntu's docker.io package)"
        return 1
    fi
}

# check_env: settings that must agree with each other. With its own API host the app host
# no longer serves /api, so the frontend has to be built to call that host.
check_env() {
    local api expected built
    api=$(read_env API_SERVER_NAME)
    built=$(read_env REACT_APP_API_BASE_URL)
    built=${built%/}
    if [ -n "$api" ]; then
        expected="https://$api"
        if [ "$built" != "$expected" ]; then
            echo "[ERROR] API_SERVER_NAME=$api, so .env needs REACT_APP_API_BASE_URL=$expected"
            echo "        (now: '${built}'). The app would call a host that no longer serves the API."
            return 1
        fi
    fi
    local shadowed=()
    local k
    for k in SERVER_NAME API_SERVER_NAME DOCS_SERVER_NAME REACT_APP_API_BASE_URL \
             HTTP_PORT HTTPS_PORT PLAIN_HTTP_PORT POSTGRES_HOST_PORT; do
        if [ -n "${!k+x}" ] && [ "${!k}" != "$(read_env "$k")" ]; then shadowed+=("$k"); fi
    done
    if [ ${#shadowed[@]} -gt 0 ]; then
        echo "[WARNING] Your shell exports ${shadowed[*]} with a value different from .env;"
        echo "          Docker Compose uses the shell's. Run: unset ${shadowed[*]}"
    fi
    return 0
}

# check_ports [SERVICE...]: makes sure the host ports the stack publishes (from
# `docker compose config`, so .env and override files count) are free, before compose fails
# halfway. Ports held by this stack's own running containers are fine. With no SERVICE, checks
# every service. Needs ss and python3; skipped without them. Call after set_compose_files.
check_ports() {
    command -v ss >/dev/null 2>&1 && command -v python3 >/dev/null 2>&1 || return 0
    local listing running svc target ip port proto line local_addr addr holder conflicts=()
    listing=$(docker compose "${COMPOSE_FILES[@]}" config --format json 2>/dev/null | python3 -c '
import json, sys
only = set(sys.argv[1:])
for name, svc in (json.load(sys.stdin).get("services") or {}).items():
    if only and name not in only:
        continue
    for p in svc.get("ports") or []:
        pub = str(p.get("published") or "")
        if pub.isdigit():
            print(name, p.get("target"), p.get("host_ip") or "0.0.0.0", pub, p.get("protocol") or "tcp")
' "$@") || return 0
    running=$(docker compose "${COMPOSE_FILES[@]}" ps --status running --services 2>/dev/null)

    while read -r svc target ip port proto; do
        [ -n "$port" ] || continue
        grep -qxF "$svc" <<<"$running" && continue   # held by our own container
        while read -r line; do
            [ -n "$line" ] || continue
            local_addr=$(awk '{print $4}' <<<"$line")
            addr=${local_addr%:*}
            # Two listeners clash unless both are on different specific addresses
            case "$addr" in
                "*" | 0.0.0.0 | "[::]" | "[$ip]" | "$ip") ;;
                *) case "$ip" in 0.0.0.0 | "::") ;; *) continue ;; esac ;;
            esac
            holder=$(grep -o 'users:(("[^"]*"' <<<"$line" | cut -d'"' -f2)
            conflicts+=("$(printf '%-12s %-22s %-22s %s' "$svc" "$ip:$port" "$(port_env_name "$svc" "$target")" "${holder:+(used by $holder)}")")
            break
        done < <(if [ "$proto" = udp ]; then ss -Hlunp "sport = :$port"; else ss -Hltnp "sport = :$port"; fi 2>/dev/null)
    done <<<"$listing"

    [ ${#conflicts[@]} -eq 0 ] && return 0
    echo "[ERROR] These host ports are already in use on this machine:"
    printf '          %-12s %-22s %-22s\n' SERVICE "HOST PORT" "SET IN .env"
    printf '          %s\n' "${conflicts[@]}"
    echo "        Give Access Hub free ports in .env (see 'sudo ss -ltnp' for what is taken)."
    echo "        If this host's own nginx holds 80/443 for other sites, set"
    echo "        HTTP_PORT=127.0.0.1:8081 and HTTPS_PORT=127.0.0.1:8444 and put Access Hub into that"
    echo "        nginx: sudo bash tools/host_nginx.sh you@example.com (README: shared server)."
    return 1
}

# port_env_name SERVICE CONTAINER_PORT: the .env variable that sets that port's host side
port_env_name() {
    case "$1:$2" in
        frontend:80) echo HTTP_PORT ;;
        frontend:443) echo HTTPS_PORT ;;
        frontend:8080) echo PLAIN_HTTP_PORT ;;
        accesshub-db:5432) echo POSTGRES_HOST_PORT ;;
        redis:6379) echo REDIS_HOST_PORT ;;
        rabbitmq:5672) echo RABBITMQ_HOST_PORT ;;
        rabbitmq:15672) echo RABBITMQ_UI_HOST_PORT ;;
        qdrant:6333) echo QDRANT_HOST_PORT ;;
        mediamtx:8554) echo MEDIAMTX_HOST_PORT ;;
        qdrant_api:8000) echo QDRANT_API_HOST_PORT ;;
        backend:5001) echo BACKEND_HOST_PORT ;;
        *) echo "(docker-compose.yml)" ;;
    esac
}

# set_compose_files: fills the COMPOSE_FILES array. Adds docker-compose.cpu.yml when the
# engine has no NVIDIA runtime (or is Kiri). COMPOSE_CPU=true/false (env or .env) forces it.
set_compose_files() {
    COMPOSE_FILES=(-f docker-compose.yml)
    local cpu engine_os runtimes reason=""
    cpu=${COMPOSE_CPU:-$(read_env COMPOSE_CPU)}
    engine_os=$(docker info --format '{{.OperatingSystem}}' 2>/dev/null)
    runtimes=$(docker info --format '{{json .Runtimes}}' 2>/dev/null)

    if [ "$engine_os" = "Kiri" ]; then
        cpu=true; reason="engine $engine_os has no GPU support"
    elif [ -z "$cpu" ] && ! grep -q nvidia <<<"$runtimes"; then
        cpu=true; reason="no NVIDIA container runtime found"
    fi

    if [ "${cpu,,}" = "true" ]; then
        COMPOSE_FILES+=(-f docker-compose.cpu.yml)
        echo "AI services run in CPU mode (${reason:-COMPOSE_CPU=true})."
    fi
}

# Webcam streamer bookkeeping (see webcam.sh)
WEBCAM_PID_FILE=.webcam.pid
WEBCAM_LOG_FILE=webcam.log
