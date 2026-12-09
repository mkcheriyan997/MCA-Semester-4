#!/usr/bin/env bash
# Run EthicLens test suites.  scripts/test.sh [unit|integration|frontend|e2e|all]  (default: all)
# integration and e2e require the running stack (scripts/start.sh).
source "$(dirname "$0")/lib.sh"
what="${1:-all}"
run_unit() { (cd "$ROOT/backend" && .venv/bin/ruff check app tests migrations && .venv/bin/python -m pytest tests/unit -q); }
run_integration() { (cd "$ROOT/backend" && ETHICLENS_RUN_INTEGRATION=1 .venv/bin/python -m pytest tests/integration -q); }
run_frontend() { (cd "$ROOT/frontend" && npm run -s lint && npm run -s typecheck && npm run -s test && npm run -s build); }
run_e2e() { (cd "$ROOT/frontend" && npx playwright test); }
case "$what" in
  unit) run_unit ;;
  integration) run_integration ;;
  frontend) run_frontend ;;
  e2e) run_e2e ;;
  all) run_unit; run_integration; run_frontend; run_e2e ;;
  *) die "unknown suite: $what" ;;
esac
log "suite '$what' passed"
