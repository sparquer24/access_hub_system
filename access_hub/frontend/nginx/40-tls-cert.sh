#!/bin/sh
# Run by the nginx image's entrypoint before nginx starts (/docker-entrypoint.d/).
# Points /etc/nginx/ssl/{fullchain,privkey}.pem at the Let's Encrypt certificate for
# SERVER_NAME once certbot has issued it, otherwise at a self-signed one so HTTPS can
# start. A background loop re-checks every TLS_RELOAD_HOURS and reloads nginx, which
# picks up renewals and the first issued certificate without a restart.
set -eu

SSL_DIR=/etc/nginx/ssl
SELF_DIR="$SSL_DIR/self-signed"
NAME="${SERVER_NAME:-localhost}"

select_cert() {
    le_dir="/etc/letsencrypt/live/$NAME"
    # A renewal config marks a certbot-managed lineage (not a stray self-signed copy).
    if [ -f "/etc/letsencrypt/renewal/$NAME.conf" ] && [ -s "$le_dir/fullchain.pem" ] && [ -s "$le_dir/privkey.pem" ]; then
        src="$le_dir"
    else
        if [ ! -s "$SELF_DIR/fullchain.pem" ]; then
            mkdir -p "$SELF_DIR"
            san="DNS:$NAME"
            for extra in ${API_SERVER_NAME:-} ${DOCS_SERVER_NAME:-}; do san="$san,DNS:$extra"; done
            openssl req -x509 -nodes -days 825 -newkey rsa:2048 \
                -keyout "$SELF_DIR/privkey.pem" -out "$SELF_DIR/fullchain.pem" \
                -subj "/CN=$NAME" -addext "subjectAltName=$san" >/dev/null 2>&1
            echo "40-tls-cert: generated a self-signed certificate for $NAME"
        fi
        src="$SELF_DIR"
    fi
    if [ "$(readlink "$SSL_DIR/fullchain.pem" 2>/dev/null || true)" != "$src/fullchain.pem" ]; then
        ln -sf "$src/fullchain.pem" "$SSL_DIR/fullchain.pem"
        ln -sf "$src/privkey.pem" "$SSL_DIR/privkey.pem"
        echo "40-tls-cert: using certificate from $src"
    fi
}

mkdir -p "$SSL_DIR"
select_cert

hours="${TLS_RELOAD_HOURS:-6}"
(
    while sleep "$((hours * 3600))"; do
        select_cert && nginx -s reload
    done
) &
