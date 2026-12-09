#!/usr/bin/env bash
# Stop EthicLens only. Processes are stopped only after verifying ownership (pidfile +
# command + working directory). Data volume is NEVER deleted by this script.
#   scripts/stop.sh          stop host processes and EthicLens containers (containers kept)
#   scripts/stop.sh --down   also remove EthicLens containers + network (volume kept)
source "$(dirname "$0")/lib.sh"

stop_proc() { # name pattern cwd
  local pid i
  if pid="$(owned_pid "$1" "$2" "$3")"; then
    log "stopping $1 (pid/pgid $pid)"
    kill -TERM -- "-$pid" 2>/dev/null || kill -TERM "$pid" 2>/dev/null || true
    for ((i = 0; i < 20; i++)); do [[ -d "/proc/$pid" ]] || break; sleep 0.5; done
    if [[ -d "/proc/$pid" ]]; then log "$1 did not exit; sending KILL"; kill -KILL -- "-$pid" 2>/dev/null || true; fi
  else
    [[ -f "$RUN_DIR/$1.pid" ]] && log "$1: pidfile stale or not owned by EthicLens; not touching that process"
    log "$1 not running"
  fi
  clear_pidfile "$1"
}

stop_proc frontend 'vite' "$ROOT/frontend"
stop_proc backend 'app.main:app' "$ROOT/backend"

if [[ "${1:-}" == "--down" ]]; then
  log "removing EthicLens containers and network (volume ethiclens_pgdata kept)"
  compose down
else
  log "stopping EthicLens containers"
  compose stop db mailpit
fi
log "done"
