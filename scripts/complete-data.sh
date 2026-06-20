#!/usr/bin/env bash
# Build a complete, searchable Normattiva corpus in one command.
#
# Usage:
#   ./scripts/complete-data.sh                    # full pipeline (ingest all + fixups + index)
#   ./scripts/complete-data.sh --update           # re-download ZIPs first
#   ./scripts/complete-data.sh --skip-ingest      # fixups only (Codici, missing laws, index)
#   ./scripts/complete-data.sh --recover-truncated   # also recover 1MB-truncated XML (slow)
#   ./scripts/complete-data.sh --docker           # run inside pipeline container
#
# Environment:
#   PROCESSED_DIR   default: ./data/processed
#   DATA_DIR        default: ./data

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DEPLOY_DIR="$ROOT/deploy"
DATA_DIR="${DATA_DIR:-$ROOT/data}"
VENV_DIR="$ROOT/.venv"
USE_DOCKER=false
PY_ARGS=()

info() { printf '→ %s\n' "$*"; }
die()  { printf '✗ %s\n' "$*" >&2; exit 1; }

while [[ $# -gt 0 ]]; do
  case "$1" in
    --docker)
      USE_DOCKER=true
      shift
      ;;
    -h|--help)
      sed -n '2,20p' "$0"
      exit 0
      ;;
    *)
      PY_ARGS+=("$1")
      shift
      ;;
  esac
done

run_local() {
  require_cmd python3
  if [[ ! -d "$VENV_DIR" ]]; then
    info "Creating virtualenv (.venv) — run once"
    python3 -m venv "$VENV_DIR"
    # shellcheck disable=SC1091
    source "$VENV_DIR/bin/activate"
    pip install -q --upgrade pip
    pip install -q -e "$ROOT"
  else
    # shellcheck disable=SC1091
    source "$VENV_DIR/bin/activate"
  fi

  export PROCESSED_DIR="${PROCESSED_DIR:-$DATA_DIR/processed}"
  export DATA_DIR="$DATA_DIR"
  mkdir -p "$DATA_DIR/raw" "$PROCESSED_DIR"

  info "PROCESSED_DIR=$PROCESSED_DIR"
  # macOS bash 3.2 + set -u treats empty "${PY_ARGS[@]}" as unbound
  if ((${#PY_ARGS[@]} > 0)); then
    exec python -m normattiva.ingestion.complete_corpus "${PY_ARGS[@]}"
  else
    exec python -m normattiva.ingestion.complete_corpus
  fi
}

run_docker() {
  require_cmd docker
  docker info >/dev/null 2>&1 || die "Docker is not running"

  [[ -f "$DEPLOY_DIR/.env" ]] || {
    info "Creating deploy/.env"
    mkdir -p "$DATA_DIR/raw" "$DATA_DIR/processed"
    cat >"$DEPLOY_DIR/.env" <<EOF
MCP_PORT=8000
PROCESSED_DATA_PATH=$DATA_DIR/processed
DATA_PATH=$DATA_DIR
LOG_LEVEL=INFO
EOF
  }

  info "Building pipeline image (if needed)..."
  docker compose -f "$DEPLOY_DIR/docker-compose.pipeline.yml" --env-file "$DEPLOY_DIR/.env" build pipeline
  info "Running complete corpus build in Docker"
  if ((${#PY_ARGS[@]} > 0)); then
    docker compose -f "$DEPLOY_DIR/docker-compose.pipeline.yml" --env-file "$DEPLOY_DIR/.env" \
      run --rm --entrypoint python pipeline -m normattiva.ingestion.complete_corpus "${PY_ARGS[@]}"
  else
    docker compose -f "$DEPLOY_DIR/docker-compose.pipeline.yml" --env-file "$DEPLOY_DIR/.env" \
      run --rm --entrypoint python pipeline -m normattiva.ingestion.complete_corpus
  fi
}

require_cmd() {
  command -v "$1" >/dev/null 2>&1 || die "Missing required command: $1"
}

if $USE_DOCKER; then
  run_docker
else
  run_local
fi