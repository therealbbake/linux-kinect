#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
# shellcheck disable=SC1091
source "${SCRIPT_DIR}/common.sh"

PREFIX="${1:-/usr/local}"
HOST="${HOST:-0.0.0.0}"
PORT="${PORT:-8080}"

require_command python3

export KINECT_WEBCAM_BIN="${KINECT_WEBCAM_BIN:-${PREFIX}/bin/Kinect_Webcam}"
export KINECT_VIDEO_DEVICE="${KINECT_VIDEO_DEVICE:-/dev/video10}"
export KINECT_SENSOR_BRIDGE_BIN="${KINECT_SENSOR_BRIDGE_BIN:-${PROJECT_DIR}/native/bin/kinect_sensor_bridge}"
export KINECT_HOST="${HOST}"
export KINECT_PORT="${PORT}"

exec python3 "${PROJECT_DIR}/services/kinect_webui/app.py"
