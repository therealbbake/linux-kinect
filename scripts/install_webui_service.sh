#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
# shellcheck disable=SC1091
source "${SCRIPT_DIR}/common.sh"

PREFIX="/usr/local"
RUN_USER="${SUDO_USER:-${USER}}"
PORT="${PORT:-8080}"
HOST="${HOST:-0.0.0.0}"
SERVICE_NAME="kinect-webui.service"
SERVICE_DEST="/etc/systemd/system/${SERVICE_NAME}"
TEMPLATE_PATH="${PROJECT_DIR}/services/systemd/kinect-webui.service.template"

usage() {
  cat <<'EOF'
Usage: ./scripts/install_webui_service.sh [options]

Options:
  --prefix PATH     Prefix where Kinect_Webcam is installed (default: /usr/local)
  --user NAME       User that should run the web UI service
  --host ADDRESS    Bind address for the web UI (default: 0.0.0.0)
  --port N          Port for the web UI (default: 8080)
  --help            Show this help
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --prefix)
      PREFIX="${2:?missing value for --prefix}"
      shift 2
      ;;
    --user)
      RUN_USER="${2:?missing value for --user}"
      shift 2
      ;;
    --host)
      HOST="${2:?missing value for --host}"
      shift 2
      ;;
    --port)
      PORT="${2:?missing value for --port}"
      shift 2
      ;;
    --help|-h)
      usage
      exit 0
      ;;
    *)
      die "Unknown argument: $1"
      ;;
  esac
done

require_command python3
detect_package_manager

if [[ "${PACKAGE_MANAGER}" == "dnf" ]]; then
  prepare_enterprise_linux_repos 1
fi

install_webcam_packages
install_webui_packages
bash "${SCRIPT_DIR}/build_sensor_bridge.sh" --prefix "${PREFIX}"

[[ -x "${PREFIX}/bin/Kinect_Webcam" ]] || warn "Kinect_Webcam was not found at ${PREFIX}/bin/Kinect_Webcam. Install the webcam fork before starting the service."
[[ -f "${TEMPLATE_PATH}" ]] || die "Missing service template: ${TEMPLATE_PATH}"

PYTHON_BIN="$(command -v python3)"

tmp_unit="$(mktemp)"
sed \
  -e "s|__PROJECT_DIR__|${PROJECT_DIR}|g" \
  -e "s|__RUN_USER__|${RUN_USER}|g" \
  -e "s|__PREFIX__|${PREFIX}|g" \
  -e "s|__SENSOR_BRIDGE_BIN__|${PROJECT_DIR}/native/bin/kinect_sensor_bridge|g" \
  -e "s|__HOST__|${HOST}|g" \
  -e "s|__PORT__|${PORT}|g" \
  -e "s|__PYTHON_BIN__|${PYTHON_BIN}|g" \
  "${TEMPLATE_PATH}" > "${tmp_unit}"

log "Installing ${SERVICE_NAME}"
sudo cp "${tmp_unit}" "${SERVICE_DEST}"
rm -f "${tmp_unit}"

sudo systemctl daemon-reload
sudo systemctl enable --now "${SERVICE_NAME}"

cat <<EOF
Installed ${SERVICE_NAME}.

Open the web UI at:
  http://${HOST}:${PORT}

Useful commands:
  sudo systemctl status ${SERVICE_NAME}
  sudo journalctl -u ${SERVICE_NAME} -f
EOF
