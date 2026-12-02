#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'EOF'
Usage:
  bash scripts/verify.sh <profile>
  bash scripts/verify.sh custom -- <command> [args...]

Profiles:
  workflow-docs
  api-smoke
  agent-api
  ui-smoke
  local-collect
  custom -- <command>
EOF
}

resolve_cmd() {
  local primary="$1"
  local fallback="${2:-}"

  if command -v "$primary" >/dev/null 2>&1; then
    printf '%s\n' "$primary"
    return 0
  fi

  if [[ -n "$fallback" ]] && command -v "$fallback" >/dev/null 2>&1; then
    printf '%s\n' "$fallback"
    return 0
  fi

  return 1
}

run() {
  printf '==> %s\n' "$*"
  "$@"
}

run_npm_script() {
  local script_name="$1"

  if [[ "${NPM_BIN:-npm}" == *.cmd ]]; then
    run cmd.exe /c "${NPM_BIN} run ${script_name}"
    return 0
  fi

  run "${NPM_BIN:-npm}" run "${script_name}"
}

if [[ $# -lt 1 ]]; then
  usage
  exit 1
fi

PROFILE="$1"
shift || true

UNDER_WSL=0
if [[ -n "${WSL_DISTRO_NAME:-}" ]] || grep -qi microsoft /proc/version 2>/dev/null; then
  UNDER_WSL=1
fi

if [[ "$UNDER_WSL" -eq 1 ]]; then
  PYTHON_BIN="$(resolve_cmd python.exe python || true)"
  NPM_BIN="$(resolve_cmd npm.cmd npm || true)"
else
  PYTHON_BIN="$(resolve_cmd python python.exe || true)"
  NPM_BIN="$(resolve_cmd npm npm.cmd || true)"
fi

case "$PROFILE" in
  workflow-docs)
    if [[ ! -f docs/standards/ENGINEERING-BASELINE.md ]]; then
      run bash -n scripts/verify.sh
      run test -f docs/public/README.md
      run test -f docs/public/development.md
      run test -f LICENSE
      run "${PYTHON_BIN:-python}" -m py_compile app.py routes.py scripts/export_opensource.py
      exit 0
    fi
    run bash -n scripts/verify.sh
    run "${PYTHON_BIN:-python}" -m py_compile scripts/init_mission.py
    run "${PYTHON_BIN:-python}" scripts/init_mission.py --dry-run workflow-docs-check "Workflow Docs Check" --date 2026-04-04
    run rg -n "L0|L1|L2|freeze gate|verify gate|closeout gate" \
      docs/standards/ENGINEERING-BASELINE.md \
      docs/runbooks/TASK-START-CHECKLIST.md \
      docs/runbooks/TASK-CLOSEOUT-CHECKLIST.md \
      docs/runbooks/CODEX-SUBAGENT-WORKFLOW.md
    run rg -n "workflow-docs|api-smoke|agent-api|ui-smoke|local-collect" \
      docs/runbooks/TEST-CATALOG.md \
      docs/SYSTEM-OVERVIEW.md \
      README.md
    run test -f docs/standards/DOC-GOVERNANCE.md
    run test -f docs/missions/_template/README.md
    run test -f AGENTS.md
    run test -f .codex/config.toml
    run find .codex/agents -maxdepth 1 -name 'aibid_*.toml'
    ;;
  api-smoke)
    run_npm_script test:api
    ;;
  agent-api)
    run_npm_script test:agent-api
    ;;
  ui-smoke)
    run_npm_script test:e2e:smoke
    ;;
  local-collect)
    run_npm_script test:local:collect
    ;;
  custom)
    if [[ "${1:-}" != "--" ]]; then
      usage
      exit 1
    fi
    shift
    if [[ $# -lt 1 ]]; then
      usage
      exit 1
    fi
    run "$@"
    ;;
  *)
    usage
    exit 1
    ;;
esac
