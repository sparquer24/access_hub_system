FROM node:20-alpine AS builder

WORKDIR /app

COPY package*.json ./
COPY patches ./patches
RUN npm install

COPY . .

# Optional fixed backend URL baked into the bundle. Empty = same origin through nginx
# (see src/config.js).
ARG REACT_APP_API_BASE_URL=
ENV REACT_APP_API_BASE_URL=$REACT_APP_API_BASE_URL

RUN npm run build


FROM nginx:1.27-alpine

RUN apk add --no-cache openssl

# The image's own entrypoint renders /etc/nginx/templates/*.template with envsubst
# and runs /docker-entrypoint.d/*.sh before starting nginx.
RUN rm -f /etc/nginx/conf.d/default.conf
COPY nginx/templates/ /etc/nginx/templates/
COPY nginx/snippets/ /etc/nginx/snippets/
COPY --chmod=755 nginx/40-tls-cert.sh /docker-entrypoint.d/40-tls-cert.sh
# A Windows checkout may have CRLF line endings, which break the shell script.
RUN sed -i 's/\r$//' /docker-entrypoint.d/40-tls-cert.sh

# API_SERVER_NAME / DOCS_SERVER_NAME empty = everything on SERVER_NAME (must be defined,
# even empty, or the template step leaves ${...} in the config)
ENV SERVER_NAME=localhost \
    API_SERVER_NAME= \
    DOCS_SERVER_NAME= \
    BACKEND_HOST=backend \
    BACKEND_PORT=5001 \
    CLIENT_MAX_BODY_SIZE=20m \
    PROXY_READ_TIMEOUT=120s \
    TLS_RELOAD_HOURS=6

COPY --from=builder /app/build /usr/share/nginx/html

EXPOSE 80 443 8080
