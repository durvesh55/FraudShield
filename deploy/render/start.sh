#!/bin/bash
# Runs the API and the web server. If either stops, the container stops, and the host starts it again.
trap 'kill $(jobs -p) 2>/dev/null' TERM INT
uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log --no-server-header &
caddy run --config /etc/caddy/Caddyfile --adapter caddyfile &
wait -n
kill $(jobs -p) 2>/dev/null
wait
exit 1
