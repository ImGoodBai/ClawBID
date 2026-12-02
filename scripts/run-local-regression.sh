#!/usr/bin/env bash
set -u

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TIMESTAMP="$(date '+%Y-%m-%dT%H-%M-%S')"
OUT_DIR="${OUT_DIR:-$ROOT_DIR/artifacts/manual-runs/$TIMESTAMP}"
SUMMARY_FILE="$OUT_DIR/summary.txt"
SERVER_LOG="$OUT_DIR/server.log"
SERVER_PID=""
APP_HOST="${APP_HOST:-127.0.0.1}"
APP_PORT="${APP_PORT:-8010}"
BASE_URL="${TEST_BASE_URL:-http://$APP_HOST:$APP_PORT}"

PASS_COUNT=0
FAIL_COUNT=0

mkdir -p "$OUT_DIR"

log() {
  printf '[%s] %s\n' "$(date '+%H:%M:%S')" "$*"
}

append_summary() {
  printf '%s\n' "$*" >>"$SUMMARY_FILE"
}

is_app_ready() {
  curl -sS "$BASE_URL/" >/dev/null 2>&1
}

cleanup() {
  if [ -n "$SERVER_PID" ]; then
    kill "$SERVER_PID" >/dev/null 2>&1 || true
    wait "$SERVER_PID" >/dev/null 2>&1 || true
  fi
}

trap cleanup EXIT

start_local_app() {
  log "Starting isolated test app at $BASE_URL"
  (
    cd "$ROOT_DIR" || exit 1
    TEST_HOST="$APP_HOST" TEST_PORT="$APP_PORT" python scripts/run_test_server.py
  ) >"$SERVER_LOG" 2>&1 &
  SERVER_PID="$!"

  for _ in $(seq 1 40); do
    if is_app_ready; then
      log "Isolated test app is ready"
      return
    fi
    sleep 1
  done

  log "BLOCKED isolated test app did not become ready"
  append_summary "[BLOCKED] isolated test app did not become ready"
  append_summary "  log: $SERVER_LOG"
  exit 2
}

run_step() {
  local name="$1"
  shift

  local safe_name
  local log_file
  local start_ts
  local end_ts
  local exit_code
  local status

  safe_name="$(printf '%s' "$name" | tr ' /:' '___')"
  log_file="$OUT_DIR/${safe_name}.log"
  start_ts="$(date '+%Y-%m-%d %H:%M:%S')"

  log "START $name"
  {
    printf '=== STEP ===\n'
    printf 'name: %s\n' "$name"
    printf 'cwd: %s\n' "$ROOT_DIR"
    printf 'start: %s\n' "$start_ts"
    printf 'command:'
    printf ' %q' "$@"
    printf '\n\n'
    (
      cd "$ROOT_DIR" || exit 1
      "$@"
    )
  } >"$log_file" 2>&1
  exit_code=$?
  end_ts="$(date '+%Y-%m-%d %H:%M:%S')"

  if [ "$exit_code" -eq 0 ]; then
    status="PASS"
    PASS_COUNT=$((PASS_COUNT + 1))
  else
    status="FAIL"
    FAIL_COUNT=$((FAIL_COUNT + 1))
  fi

  {
    printf '\n=== RESULT ===\n'
    printf 'status: %s\n' "$status"
    printf 'exit_code: %s\n' "$exit_code"
    printf 'end: %s\n' "$end_ts"
  } >>"$log_file"

  append_summary "[$status] $name"
  append_summary "  exit_code: $exit_code"
  append_summary "  log: $log_file"
  append_summary "  start: $start_ts"
  append_summary "  end: $end_ts"
  append_summary ""

  log "$status $name (log: $log_file)"
}

{
  printf 'Local regression collection\n'
  printf 'timestamp: %s\n' "$TIMESTAMP"
  printf 'root: %s\n' "$ROOT_DIR"
  printf 'out_dir: %s\n' "$OUT_DIR"
  printf '\n'
} >"$SUMMARY_FILE"

start_local_app

run_step "api-smoke" python -m unittest discover -s tests/api -p 'test_*.py'
run_step "agent-api-readiness" env TEST_ARTIFACT_DIR="$OUT_DIR/agent-api" python tests/run_agent_api_readiness.py
run_step "ui-smoke" env TEST_BASE_URL="$BASE_URL" TEST_ARTIFACT_DIR="$OUT_DIR/ui-smoke" node scripts/run-ui-smoke.mjs

append_summary "Totals:"
append_summary "  passed: $PASS_COUNT"
append_summary "  failed: $FAIL_COUNT"
append_summary ""
append_summary "Artifacts:"
append_summary "  summary: $SUMMARY_FILE"
append_summary "  server_log: $SERVER_LOG"
append_summary "  agent_api_artifacts: $OUT_DIR/agent-api"
append_summary "  ui_artifacts: $OUT_DIR/ui-smoke"

log "DONE passed=$PASS_COUNT failed=$FAIL_COUNT"
log "SUMMARY $SUMMARY_FILE"

if [ "$FAIL_COUNT" -gt 0 ]; then
  exit 1
fi
