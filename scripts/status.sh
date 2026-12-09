#!/usr/bin/env bash
# Show EthicLens component status (read-only).
source "$(dirname "$0")/lib.sh"
echo "== containers (project ethiclens)"
compose ps --format 'table {{.Name}}\t{{.Status}}\t{{.Ports}}' || true
echo "== host processes"
bpid="$(owned_pid backend 'app.main:app' "$ROOT/backend" || true)"
fpid="$(owned_pid frontend 'vite' "$ROOT/frontend" || true)"
for pair in "backend:$bpid" "frontend:$fpid"; do
  n="${pair%%:*}"; p="${pair#*:}"
  if [[ -n "$p" ]]; then printf '%-9s running (pid %s)\n' "$n" "$p"; else printf '%-9s stopped\n' "$n"; fi
done
echo "== listeners"
ss -ltnH | awk '{print $4}' | grep -E ":(${BACKEND_PORT}|${FRONTEND_PORT}|${DB_PORT}|${SMTP_PORT}|${MAILPIT_UI_PORT})$" | sort || true
echo "== readiness"
curl -sS --max-time 10 "http://127.0.0.1:$BACKEND_PORT/api/v1/health/ready" 2>/dev/null || echo "backend not reachable"
echo
