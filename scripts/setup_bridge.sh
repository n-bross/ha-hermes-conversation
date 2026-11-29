#!/usr/bin/env bash
# Create or update the bridge virtualenv. Run once, and again after updating the repo.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
VENV="${ROOT}/bridge/.venv"
LOCK="${ROOT}/bridge/.venv.lock"

# mkdir is atomic: serializes concurrent setups (no flock on macOS).
until mkdir "${LOCK}" 2>/dev/null; do
    echo "Waiting for another setup to finish (remove ${LOCK} if stale)..."
    sleep 2
done
trap 'rmdir "${LOCK}"' EXIT

rm -f "${VENV}/.ready"
if [[ ! -x "${VENV}/bin/pip" ]]; then
    rm -rf "${VENV}"
    python3 -m venv "${VENV}"
fi
"${VENV}/bin/pip" install -q -r "${ROOT}/bridge/requirements.txt"
"${VENV}/bin/python" -c "import uvicorn, fastapi, websockets"
touch "${VENV}/.ready"
echo "Bridge environment ready at ${VENV}"
