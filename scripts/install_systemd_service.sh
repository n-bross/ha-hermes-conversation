#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
SYSTEMD_USER_DIR="${HOME}/.config/systemd/user"
ENV_FILE="${HOME}/.config/hermes-bridge.env"
SERVICE_FILE="${SYSTEMD_USER_DIR}/hermes-bridge.service"

case "${REPO_ROOT}" in
    *[\"\\$'\n']*)
        echo "Repository path contains characters systemd cannot take here: ${REPO_ROOT}" >&2
        exit 1
        ;;
esac

if [[ ! -x "${REPO_ROOT}/bridge/.venv/bin/uvicorn" ]]; then
    echo "Warning: bridge environment missing; run scripts/setup_bridge.sh before starting the service." >&2
fi

mkdir -p "${SYSTEMD_USER_DIR}" "$(dirname "${ENV_FILE}")"

# systemd treats % as a specifier; sed treats \ & and the delimiter specially.
root_systemd="${REPO_ROOT//\%/%%}"
root_sed="$(printf '%s' "${root_systemd}" | sed -e 's/[\\&|]/\\&/g')"
sed "s|@REPO_ROOT@|${root_sed}|g" "${REPO_ROOT}/examples/systemd/hermes-bridge.service" > "${SERVICE_FILE}.tmp"
mv "${SERVICE_FILE}.tmp" "${SERVICE_FILE}"

# Create the env file private from the start and never overwrite an existing one:
# `ln` fails atomically if the target (or a dangling symlink) already exists.
tmp_env="$(umask 077 && mktemp "${ENV_FILE}.XXXXXX")"
cat "${REPO_ROOT}/examples/bridge.env.example" > "${tmp_env}"
if ln "${tmp_env}" "${ENV_FILE}" 2>/dev/null; then
    echo "Created example env file at ${ENV_FILE}"
else
    echo "Keeping existing ${ENV_FILE}"
fi
rm -f "${tmp_env}"

systemctl --user daemon-reload
systemctl --user enable hermes-bridge

echo "Service installed at ${SERVICE_FILE}"
echo "Edit ${ENV_FILE} then run: systemctl --user start hermes-bridge"
