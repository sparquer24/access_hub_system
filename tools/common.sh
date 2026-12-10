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
    for k in SERVER_NAME API_SERVER_NAME DOCS_SERVER_NAME REACT_APP_API_BASE_URL; do
        if [ -n "${!k+x}" ] && [ "${!k}" != "$(read_env "$k")" ]; then shadowed+=("$k"); fi
    done
    if [ ${#shadowed[@]} -gt 0 ]; then
        echo "[WARNING] Your shell exports ${shadowed[*]} with a value different from .env;"
        echo "          Docker Compose uses the shell's. Run: unset ${shadowed[*]}"
    fi
    return 0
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
