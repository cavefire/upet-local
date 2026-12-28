#!/bin/sh
# Runs all tests in Docker with their own containers and volumes, then removes them.
# ./test.sh --home-assistant also tests the component in a real Home Assistant (downloads its image, about 2 GB).
set -e
cd "$(dirname "$0")"
dc() { docker compose -f compose.yaml -f compose.test.yaml "$@"; }
logs=$(mktemp -d)
trap 'rm -rf "$logs"; dc down -v --remove-orphans >/dev/null 2>&1' EXIT
failed() { echo "FAILED: $1"; cat "$logs/$1" 2>/dev/null || true; dc logs app haapp | tail -60; exit 1; }

dc down -v --remove-orphans >/dev/null 2>&1 || true
echo "Building. This also checks and tests the web interface."
dc build -q app tests
dc up -d --wait app haapp
dc run --rm --no-deps -T tests /tests/test_formats.py >"$logs/formats" 2>&1 & formats=$!
dc run --rm --no-deps -T hatests /tests/test_ha_app.py >"$logs/ha-app" 2>&1 & ha_app=$!
dc run --rm -T tests /tests/test_e2e.py || failed e2e
wait $formats || failed formats
wait $ha_app || failed ha-app
tail -qn 1 "$logs"/*
echo "Restarting everything, then checking that nothing was lost"
dc rm -sf app >/dev/null 2>&1
dc up -d --wait app
dc run --rm -T -e PHASE=after-restart tests /tests/test_e2e.py || failed e2e
[ "$1" != "--home-assistant" ] || ./tests/homeassistant/run.sh
echo "All tests passed."
