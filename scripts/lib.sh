# Shared helpers for EthicLens scripts. Source only; operates on EthicLens resources only.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUN_DIR="$ROOT/.run"
mkdir -p "$RUN_DIR"
export OTEL_SDK_DISABLED=true

if [[ -f "$ROOT/.env" ]]; then set -a; . "$ROOT/.env"; set +a; fi
BACKEND_PORT="${ETHICLENS_BACKEND_PORT:-8000}"
FRONTEND_PORT="${ETHICLENS_FRONTEND_PORT:-5173}"
DB_PORT="${ETHICLENS_DB_PORT:-55432}"
SMTP_PORT="${ETHICLENS_SMTP_PORT:-1025}"
MAILPIT_UI_PORT="${ETHICLENS_MAILPIT_UI_PORT:-8025}"

compose() { docker compose -f "$ROOT/docker-compose.yml" --project-directory "$ROOT" -p ethiclens "$@"; }
log() { printf '[ethiclens] %s\n' "$*"; }
die() { printf '[ethiclens] ERROR: %s\n' "$*" >&2; exit 1; }

port_listening() { [[ -n "$(ss -ltnH "sport = :$1" 2>/dev/null)" ]]; }

# Is the port published by one of OUR compose containers?
port_owned_by_compose() {
  compose ps --format json 2>/dev/null | grep -q "\"PublishedPort\":$1[,}]"
}

# Verify a pidfile process belongs to this project: expected command + cwd inside ROOT.
owned_pid() { # name pattern expected_cwd
  local pidfile="$RUN_DIR/$1.pid" pattern="$2" cwd="$3" pid
  [[ -f "$pidfile" ]] || return 1
  pid="$(cat "$pidfile")"
  [[ "$pid" =~ ^[0-9]+$ ]] && [[ -d "/proc/$pid" ]] || return 1
  tr '\0' ' ' < "/proc/$pid/cmdline" | grep -q -- "$pattern" || return 1
  [[ "$(readlink -f "/proc/$pid/cwd")" == "$cwd" ]] || return 1
  echo "$pid"
}

clear_pidfile() { # name
  local name="${1:?}"
  rm -f -- "${RUN_DIR:?}/${name:?}.pid"
}

wait_http() { # url seconds
  local i
  for ((i = 0; i < $2 * 2; i++)); do
    curl -fsS -o /dev/null --max-time 2 "$1" 2>/dev/null && return 0
    sleep 0.5
  done
  return 1
}

wait_healthy() { # container seconds
  local i s
  for ((i = 0; i < $2; i++)); do
    s="$(docker inspect -f '{{.State.Health.Status}}' "$1" 2>/dev/null || true)"
    [[ "$s" == "healthy" ]] && return 0
    sleep 1
  done
  return 1
}
