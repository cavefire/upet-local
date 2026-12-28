#!/bin/sh
# Needs the images that ../../test.sh builds.
set -e
cd "$(dirname "$0")/../.."
dc() { docker compose -f compose.yaml -f tests/homeassistant/compose.yaml "$@"; }
trap 'dc down -v --remove-orphans >/dev/null 2>&1' EXIT
dc up -d app official ha >/dev/null 2>&1
dc run --rm -T drive || { dc logs ha app | grep -v DEBUG | tail -60; exit 1; }
# Home Assistant warns about every custom component. Nothing else may show up.
if dc logs --no-log-prefix ha | grep -E 'WARNING|ERROR|Traceback' | grep -iE 'upet' | grep -vE 'which has not been tested|the connection was lost'; then
  echo "FAILED: problems in Home Assistant's log"; exit 1
fi
