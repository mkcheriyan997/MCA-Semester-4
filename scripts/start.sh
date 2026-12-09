#!/usr/bin/env bash
# Start EthicLens dev stack: PostgreSQL+pgvector and Mailpit (Docker, project "ethiclens"),
# Alembic migrations, FastAPI backend and Vite frontend (host, 127.0.0.1 only).
# Idempotent: already-running EthicLens components are left as they are.
source "$(dirname "$0")/lib.sh"
[[ -f "$ROOT/.env" ]] || die ".env missing: run scripts/setup.sh first"
[[ -x "$ROOT/backend/.venv/bin/uvicorn" ]] || die "backend venv missing: run scripts/setup.sh"
[[ -d "$ROOT/frontend/node_modules" ]] || die "frontend deps missing: run scripts/setup.sh"

# 1. Port preflight: a port may be busy only if it is already held by EthicLens.
for p in "$DB_PORT" "$SMTP_PORT" "$MAILPIT_UI_PORT"; do
  if port_listening "$p" && ! port_owned_by_compose "$p"; then
    die "port $p is in use by a non-EthicLens process; refusing to start"
  fi
done
backend_pid="$(owned_pid backend 'app.main:app' "$ROOT/backend" || true)"
frontend_pid="$(owned_pid frontend 'vite' "$ROOT/frontend" || true)"
if [[ -z "$backend_pid" ]] && port_listening "$BACKEND_PORT"; then die "port $BACKEND_PORT busy (not EthicLens backend)"; fi
if [[ -z "$frontend_pid" ]] && port_listening "$FRONTEND_PORT"; then die "port $FRONTEND_PORT busy (not EthicLens frontend)"; fi

# 2. Containers
log "starting containers (project: ethiclens)"
compose up -d db mailpit
wait_healthy ethiclens-postgres 60 || die "ethiclens-postgres not healthy"
wait_healthy ethiclens-mailpit 60 || die "ethiclens-mailpit not healthy"

# 3. Migrations (creates the pgvector extension)
log "applying migrations"
(cd "$ROOT/backend" && .venv/bin/alembic upgrade head)

# 4. Backend (host venv so it can reach localhost-only Ollama)
if [[ -n "$backend_pid" ]]; then
  log "backend already running (pid $backend_pid)"
else
  log "starting backend on 127.0.0.1:$BACKEND_PORT"
  (
    cd "$ROOT/backend"
    setsid nohup .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port "$BACKEND_PORT" \
      > "$RUN_DIR/backend.log" 2>&1 < /dev/null &
    echo $! > "$RUN_DIR/backend.pid"
  )
  wait_http "http://127.0.0.1:$BACKEND_PORT/api/v1/health/live" 30 || die "backend did not start (see .run/backend.log)"
fi

# 5. Frontend
if [[ -n "$frontend_pid" ]]; then
  log "frontend already running (pid $frontend_pid)"
else
  log "starting frontend on 127.0.0.1:$FRONTEND_PORT"
  (
    cd "$ROOT/frontend"
    setsid nohup node_modules/.bin/vite --host 127.0.0.1 --port "$FRONTEND_PORT" --strictPort \
      > "$RUN_DIR/frontend.log" 2>&1 < /dev/null &
    echo $! > "$RUN_DIR/frontend.pid"
  )
  wait_http "http://127.0.0.1:$FRONTEND_PORT/" 30 || die "frontend did not start (see .run/frontend.log)"
fi

"$ROOT/scripts/status.sh"
