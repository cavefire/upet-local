# One image for both ways of installing: as an app in Home Assistant, and with Docker Compose.
FROM node:24-alpine AS web
RUN npm install --global pnpm@11.25.0
WORKDIR /web
COPY frontend/package.json frontend/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY frontend .
RUN pnpm run check && pnpm run build

FROM python:3.13-alpine
ARG BUILD_VERSION=local
ARG BUILD_ARCH="amd64|aarch64"
LABEL io.hass.type="app" io.hass.version="${BUILD_VERSION}" io.hass.arch="${BUILD_ARCH}" \
      org.opencontainers.image.title="UPET Local" \
      org.opencontainers.image.source="https://github.com/cavefire/upet-local"
RUN apk add --no-cache mosquitto openssl su-exec \
 && addgroup -g 1883 upet && adduser -D -H -u 1883 -G upet upet \
 && install -d -o upet -g upet -m 700 /data /mqtt
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY config.yaml run.sh ./
COPY upet upet
COPY --from=web /web/dist web
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
EXPOSE 8080 8443 8444 21000
HEALTHCHECK --interval=15s --timeout=4s --start-period=20s \
  CMD port=8080; [ -z "$SUPERVISOR_TOKEN" ] || port=8099; wget -qO /dev/null "http://127.0.0.1:$port/health" || exit 1
CMD ["/app/run.sh"]
