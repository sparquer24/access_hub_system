#!/usr/bin/env bash
# Issues one Let's Encrypt certificate for SERVER_NAME plus API_SERVER_NAME and
# DOCS_SERVER_NAME when set (read from .env), then restarts nginx so it switches from the
# self-signed certificate. Renewals are automatic after that (the certbot service). Run it
# on the server, with the stack already started:
#   bash tools/issue_cert.sh you@example.com
# Run it again after adding a host name: the certificate is expanded.
# Needs: every name is a DNS name whose A record points at this server, and port 80 is
# reachable from the internet (cloud firewall / security group and ufw).
source "$(dirname "$0")/common.sh"

email=${1:-}
name=$(read_env SERVER_NAME)
names=("$name")
for extra in "$(read_env API_SERVER_NAME)" "$(read_env DOCS_SERVER_NAME)"; do
    [ -n "$extra" ] && names+=("$extra")
done

if [ -z "$email" ]; then
    echo "Usage: bash tools/issue_cert.sh you@example.com"
    echo "       (Let's Encrypt sends expiry warnings to this address)"
    exit 1
fi
case "$name" in
    "" | localhost | _)
        echo "[ERROR] Set SERVER_NAME in .env to your domain (e.g. access.example.com) first."
        exit 1 ;;
esac
if [[ "$name" =~ ^[0-9.]+$ ]]; then
    echo "[ERROR] SERVER_NAME=$name is an IP address; Let's Encrypt needs a DNS name."
    echo "        Use a domain, or ${name//./-}.sslip.io which points at that IP."
    exit 1
fi

http_port=$(read_env HTTP_PORT)
http_port=${http_port:-80}
if [ "${http_port##*:}" != 80 ] || [[ "$http_port" == 127.* ]]; then
    echo "[ERROR] HTTP_PORT=$http_port: the container does not hold the public port 80, so Let's"
    echo "        Encrypt cannot reach it. If this host's own nginx holds 80/443, use instead:"
    echo "        sudo bash tools/host_nginx.sh you@example.com"
    exit 1
fi

ensure_docker || exit 1

if ! docker compose ps --status running --services 2>/dev/null | grep -qx frontend; then
    echo "[ERROR] nginx (frontend service) is not running. Start the stack first: ./start.sh"
    exit 1
fi

domain_args=()
for host in "${names[@]}"; do
    resolved=$(getent ahostsv4 "$host" 2>/dev/null | awk '{print $1; exit}')
    if [ -z "$resolved" ]; then
        echo "[ERROR] $host does not resolve. Create a DNS A record pointing at this server's"
        echo "        public IP, wait for it to propagate, then run this again."
        exit 1
    fi
    echo "$host resolves to $resolved (must be this server's public IP)."
    domain_args+=(-d "$host")
done

# One certificate (named after SERVER_NAME, where nginx looks for it) for every host
docker compose run --rm --entrypoint certbot certbot certonly --webroot -w /var/www/certbot \
    "${domain_args[@]}" --cert-name "$name" --expand \
    --email "$email" --agree-tos --no-eff-email --non-interactive \
    || { echo; echo "[ERROR] Certificate request failed. Check that port 80 is open to the internet."; exit 1; }

docker compose restart frontend
echo
echo "Done."
echo "  App:     https://$name"
[ -n "$(read_env API_SERVER_NAME)" ] && echo "  API:     https://$(read_env API_SERVER_NAME)/api/health"
[ -n "$(read_env DOCS_SERVER_NAME)" ] && echo "  Swagger: https://$(read_env DOCS_SERVER_NAME)"
exit 0
