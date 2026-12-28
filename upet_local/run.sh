#!/bin/sh
# Home Assistant starts the container as root, with a data folder that belongs to root. The app never runs as root.
set -e
if [ "$(id -u)" = 0 ]; then
  chown -R upet:upet /data
  exec su-exec upet python -m upet
fi
exec python -m upet
