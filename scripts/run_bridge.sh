#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
VENV="${ROOT}/bridge/.venv"

if [[ ! -f "${VENV}/.ready" ]]; then
    echo "Bridge environment not set up; run scripts/setup_bridge.sh first." >&2
    exit 1
fi

cd "${ROOT}"

HOST="${HERMES_BRIDGE_HOST:-127.0.0.1}"
PORT="${HERMES_BRIDGE_PORT:-8787}"

echo "Starting Hermes bridge on ${HOST}:${PORT}"
exec "${VENV}/bin/uvicorn" bridge.app:app --host "${HOST}" --port "${PORT}"
