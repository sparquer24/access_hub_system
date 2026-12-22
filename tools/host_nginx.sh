#!/usr/bin/env bash
# For a server whose own nginx already uses ports 80 and 443 (it hosts other sites): adds an
# Access Hub site to that nginx. The host nginx terminates HTTPS for SERVER_NAME,
# API_SERVER_NAME and DOCS_SERVER_NAME and forwards them to the Access Hub nginx container
# on PLAIN_HTTP_PORT, which routes them to the web app, the API and Swagger as usual.
# The host's other sites are not touched; a config that fails `nginx -t` is rolled back.
#
# 1. .env: move the container off 80/443 (published on localhost only, unused), e.g.
#      HTTP_PORT=127.0.0.1:8081
#      HTTPS_PORT=127.0.0.1:8444
#      PLAIN_HTTP_PORT=127.0.0.1:3000
#    then ./start.sh
# 2. sudo bash tools/host_nginx.sh you@example.com
#
# The first run issues one Let's Encrypt certificate for all the names with the host's certbot
# (webroot; certbot's own timer renews it and reloads nginx). Later runs only rewrite the site;
# run it again after changing a host name, PLAIN_HTTP_PORT or CLIENT_MAX_BODY_SIZE.
# Do not use tools/issue_cert.sh on such a server: it needs port 80 inside the container.
source "$(dirname "$0")/common.sh"

SITE=accesshub
SITE_FILE=/etc/nginx/sites-available/$SITE
# nginx reads sites-enabled/* in name order, and the first server on a port is the default for
# unknown host names. "zz-" loads this site last, so the host's existing default stays default.
SITE_LINK=/etc/nginx/sites-enabled/zz-$SITE
ACME_ROOT=/var/www/accesshub-acme
email=${1:-}

if [ "$(id -u)" -ne 0 ]; then
    echo "[ERROR] Run it as root: sudo bash tools/host_nginx.sh you@example.com"
    exit 1
fi
if ! command -v nginx >/dev/null 2>&1 || [ ! -d /etc/nginx/sites-enabled ]; then
    echo "[ERROR] No host nginx with /etc/nginx/sites-enabled here. This script is only for a"
    echo "        server whose own nginx holds ports 80/443; otherwise use tools/issue_cert.sh."
    exit 1
fi

# --- Settings from .env ----------------------------------------------------------------------
name=$(read_env SERVER_NAME)
case "$name" in
    "" | localhost | _)
        echo "[ERROR] Set SERVER_NAME in .env to the app's domain first."
        exit 1 ;;
esac
if [[ "$name" =~ ^[0-9.]+$ ]]; then
    echo "[ERROR] SERVER_NAME=$name is an IP address; Let's Encrypt needs a DNS name."
    exit 1
fi
names=("$name")
for extra in "$(read_env API_SERVER_NAME)" "$(read_env DOCS_SERVER_NAME)"; do
    [ -n "$extra" ] && names+=("$extra")
done

# The container must not publish 80/443 itself: they belong to the host nginx.
for pair in HTTP_PORT:80 HTTPS_PORT:443; do
    var=${pair%%:*}
    value=$(read_env "$var")
    value=${value:-${pair#*:}}
    if [ "${value##*:}" = 80 ] || [ "${value##*:}" = 443 ]; then
        echo "[ERROR] .env has $var=$value: the container would take that port from the host nginx."
        echo "        Set HTTP_PORT=127.0.0.1:8081 and HTTPS_PORT=127.0.0.1:8444 (any free ports),"
        echo "        then ./start.sh, then run this again."
        exit 1
    fi
done

plain=$(read_env PLAIN_HTTP_PORT)
plain=${plain:-3000}
plain_port=${plain##*:}
if ! [[ "$plain_port" =~ ^[0-9]+$ ]]; then
    echo "[ERROR] PLAIN_HTTP_PORT=$plain in .env is not a port (expected e.g. 127.0.0.1:3000)."
    exit 1
fi
plain_addr=127.0.0.1
if [[ "$plain" == *:* ]]; then
    plain_addr=${plain%:*}
    [ "$plain_addr" = 0.0.0.0 ] && plain_addr=127.0.0.1
else
    echo "[WARNING] PLAIN_HTTP_PORT=$plain publishes the app unencrypted on every interface"
    echo "          (Docker bypasses ufw). Use PLAIN_HTTP_PORT=127.0.0.1:$plain_port in .env."
fi
upstream="$plain_addr:$plain_port"

max_body=$(read_env CLIENT_MAX_BODY_SIZE)
max_body=${max_body:-20m}

# --- Is the container answering? ---------------------------------------------------------------
if command -v curl >/dev/null 2>&1; then
    code=$(curl -s -o /dev/null -m 5 -w '%{http_code}' -H "Host: $name" "http://$upstream/" || true)
    if [ "$code" != 200 ]; then
        echo "[WARNING] The Access Hub nginx does not answer on http://$upstream (HTTP $code)."
        echo "          Start the stack (./start.sh) with PLAIN_HTTP_PORT=$plain; until then the"
        echo "          site returns 502."
    else
        api_host=$(read_env API_SERVER_NAME)
        api_host=${api_host:-$name}
        api_code=$(curl -s -o /dev/null -m 5 -w '%{http_code}' -H "Host: $api_host" "http://$upstream/api/health" || true)
        if [ "$api_code" != 200 ]; then
            echo "[WARNING] The Access Hub backend does not answer on http://$upstream/api/health (HTTP $api_code)."
            echo "          Wait for backend startup/migrations (./start.sh); until then API"
            echo "          requests return 502."
        fi
    fi
fi

# --- Certificate state -------------------------------------------------------------------------
cert_dir=/etc/letsencrypt/live/$name
have_cert=0
[ -s "$cert_dir/fullchain.pem" ] && [ -s "$cert_dir/privkey.pem" ] && have_cert=1
need_issue=0
if [ "$have_cert" = 1 ]; then
    sans=$(openssl x509 -in "$cert_dir/fullchain.pem" -noout -text 2>/dev/null | grep -o 'DNS:[^,[:space:]]*')
    for host in "${names[@]}"; do
        grep -qxF "DNS:$host" <<<"$sans" || need_issue=1
    done
else
    need_issue=1
fi

ipv6=0
[ -f /proc/net/if_inet6 ] && ipv6=1

# render WITH_TLS: prints the site config
render() {
    local tls=$1
    cat <<EOF
# Access Hub, written by tools/host_nginx.sh from the project's .env. Run that script again
# instead of editing this file: it is overwritten.
# Forwards ${names[*]}
# to the Access Hub nginx container (PLAIN_HTTP_PORT), which routes the web app, API and Swagger.

map \$http_upgrade \$accesshub_connection {
    default upgrade;
    ''      close;
}

server {
    listen 80;
EOF
    [ "$ipv6" = 1 ] && echo "    listen [::]:80;"
    cat <<EOF
    server_name ${names[*]};

    location /.well-known/acme-challenge/ {
        root $ACME_ROOT;
    }

EOF
    if [ "$tls" = 1 ]; then
        cat <<'EOF'
    location / {
        return 301 https://$host$request_uri;
    }
}

server {
    listen 443 ssl;
EOF
        [ "$ipv6" = 1 ] && echo "    listen [::]:443 ssl;"
        cat <<EOF
    server_name ${names[*]};

    ssl_certificate     $cert_dir/fullchain.pem;
    ssl_certificate_key $cert_dir/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_session_cache shared:accesshub_ssl:10m;
    ssl_session_timeout 1d;

EOF
    fi
    cat <<EOF
    client_max_body_size $max_body;

    # Socket.IO: real-time alerts and the live camera view (websocket)
    location /socket.io/ {
        proxy_pass http://$upstream;
        proxy_http_version 1.1;
        proxy_set_header Upgrade \$http_upgrade;
        proxy_set_header Connection \$accesshub_connection;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$remote_addr;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_read_timeout 1h;
        proxy_send_timeout 1h;
        proxy_buffering off;
    }

    location / {
        proxy_pass http://$upstream;
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$remote_addr;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_read_timeout 120s;
    }
}
EOF
}

# install_site WITH_TLS: writes the site, checks the whole nginx config, reloads. Restores the
# previous site (or removes the new one) when nginx -t fails, so the other sites keep running.
install_site() {
    local tmp backup=""
    tmp=$(mktemp)
    render "$1" >"$tmp"
    if [ -f "$SITE_FILE" ]; then
        backup=$(mktemp)
        cp "$SITE_FILE" "$backup"
    fi
    install -m 644 "$tmp" "$SITE_FILE"
    rm -f "$tmp"
    ln -sfn "$SITE_FILE" "$SITE_LINK"
    if ! nginx -t; then
        echo
        echo "[ERROR] nginx rejected the config above; the previous state is restored."
        if [ -n "$backup" ]; then
            cp "$backup" "$SITE_FILE"
        else
            rm -f "$SITE_FILE" "$SITE_LINK"
        fi
        rm -f "$backup"
        return 1
    fi
    rm -f "$backup"
    systemctl reload nginx
    echo "Host nginx reloaded with $SITE_FILE."
}

mkdir -p "$ACME_ROOT"

if [ "$need_issue" = 1 ]; then
    if [ -z "$email" ]; then
        echo "Usage: sudo bash tools/host_nginx.sh you@example.com"
        echo "       (a certificate for ${names[*]} is needed; Let's Encrypt sends expiry warnings there)"
        exit 1
    fi
    if ! command -v certbot >/dev/null 2>&1; then
        echo "[ERROR] certbot is not installed on the host: sudo apt install certbot"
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

    # Port 80 must answer the challenge first. Keep HTTPS up while expanding an existing cert.
    install_site "$have_cert" || exit 1
    if ! certbot certonly --webroot -w "$ACME_ROOT" --cert-name "$name" "${domain_args[@]}" --expand \
            --email "$email" --agree-tos --no-eff-email --non-interactive \
            --deploy-hook "systemctl reload nginx"; then
        echo
        echo "[ERROR] Certificate request failed. Check the DNS records and that port 80 is open"
        if [ "$have_cert" = 1 ]; then
            echo "        to the internet. Keeping the existing HTTPS certificate for now (new names may lack coverage)."
        else
            echo "        to the internet. The site is installed without HTTPS for now."
        fi
        exit 1
    fi
fi

install_site 1 || exit 1
echo
echo "Done."
echo "  App:     https://$name"
[ -n "$(read_env API_SERVER_NAME)" ] && echo "  API:     https://$(read_env API_SERVER_NAME)/api/health"
[ -n "$(read_env DOCS_SERVER_NAME)" ] && echo "  Swagger: https://$(read_env DOCS_SERVER_NAME)"
exit 0
