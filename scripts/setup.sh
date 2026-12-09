#!/usr/bin/env bash
# Repeatable project-local setup. No sudo, no system-wide changes.
#   scripts/setup.sh            create/complete .env (random secrets), backend venv, frontend deps, Playwright chromium
#   scripts/setup.sh --relock   also regenerate backend/requirements.lock (runtime) and requirements-dev.lock
source "$(dirname "$0")/lib.sh"

gen() { python3 -c 'import secrets; print(secrets.token_urlsafe(32))'; }
gen_aes() { python3 -c 'import secrets,base64; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())'; }

if [[ ! -f "$ROOT/.env" ]]; then
  cp "$ROOT/.env.example" "$ROOT/.env"
  chmod 600 "$ROOT/.env"
  log "created .env from .env.example"
fi
# Add keys introduced in later checkpoints (values from .env.example; secrets filled below).
while IFS= read -r line; do
  key="${line%%=*}"
  [[ "$line" =~ ^ETHICLENS_[A-Z0-9_]+= ]] || continue
  grep -qE "^${key}=" "$ROOT/.env" || { echo "$line" >> "$ROOT/.env"; log "added $key to .env"; }
done < "$ROOT/.env.example"
# Fill every secret that is missing or still a placeholder; never overwrite a real value.
ensure_secret() { # VAR generator
  local cur
  cur="$(grep -E "^$1=" "$ROOT/.env" | tail -1 | cut -d= -f2- || true)"
  if [[ -z "$cur" || "$cur" == "change-me" ]]; then
    local val; val="$($2)"
    if grep -qE "^$1=" "$ROOT/.env"; then sed -i "s|^$1=.*|$1=$val|" "$ROOT/.env"; else echo "$1=$val" >> "$ROOT/.env"; fi
    log "generated $1 in .env (not committed)"
  fi
}
ensure_secret ETHICLENS_DB_PASSWORD gen
ensure_secret ETHICLENS_DB_APP_PASSWORD gen
ensure_secret ETHICLENS_SECRET_KEY gen
ensure_secret ETHICLENS_MFA_ENCRYPTION_KEY gen_aes
chmod 600 "$ROOT/.env"

cd "$ROOT/backend"
[[ -x .venv/bin/python ]] || python3 -m venv .venv
.venv/bin/python -m pip install -q --upgrade pip==26.3
.venv/bin/python -m pip install -q -r requirements-dev.lock
if [[ "${1:-}" == "--relock" ]]; then
  .venv/bin/python -m pip install -q -r requirements-dev.txt
  tmp="$(mktemp -d)"
  python3 -m venv "$tmp/rt" && "$tmp/rt/bin/pip" install -q --upgrade pip==26.3 && "$tmp/rt/bin/pip" install -q -r requirements.txt
  { echo "# Runtime lock (Python 3.10.12): fresh venv + 'pip install -r requirements.txt' + 'pip freeze'. Regenerate: scripts/setup.sh --relock"; "$tmp/rt/bin/pip" freeze; } > requirements.lock
  { echo "# Dev lock (Python 3.10.12): runtime + requirements-dev.txt. Regenerate: scripts/setup.sh --relock"; .venv/bin/pip freeze; } > requirements-dev.lock
  rm -rf -- "${tmp:?}"
  log "requirements.lock and requirements-dev.lock regenerated"
fi
.venv/bin/python -m pip check

cd "$ROOT/frontend"
npm ci --no-audit --no-fund
npx playwright install chromium
log "setup complete"
