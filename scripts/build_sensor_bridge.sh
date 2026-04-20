#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
# shellcheck disable=SC1091
source "${SCRIPT_DIR}/common.sh"

PREFIX="/usr/local"
OUTPUT_DIR="${PROJECT_DIR}/native/bin"
SOURCE_FILE="${PROJECT_DIR}/native/kinect_sensor_bridge.cpp"

usage() {
  cat <<'EOF'
Usage: ./scripts/build_sensor_bridge.sh [options]

Options:
  --prefix PATH      Prefix where libfreenect2 was installed (default: /usr/local)
  --output-dir PATH  Directory for the built native bridge binary
  --help             Show this help
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --prefix)
      PREFIX="${2:?missing value for --prefix}"
      shift 2
      ;;
    --output-dir)
      OUTPUT_DIR="${2:?missing value for --output-dir}"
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

require_command pkg-config
require_command g++

export PKG_CONFIG_PATH="${PREFIX}/lib/pkgconfig:${PREFIX}/lib64/pkgconfig:${PKG_CONFIG_PATH:-}"

opencv_pkg=""
if pkg-config --exists opencv4; then
  opencv_pkg="opencv4"
elif pkg-config --exists opencv; then
  opencv_pkg="opencv"
else
  die "OpenCV pkg-config metadata was not found. Install the OpenCV development package first."
fi

pkg-config --exists libfreenect2 || die "libfreenect2 pkg-config metadata was not found under ${PREFIX}. Install libfreenect2 first."

mkdir -p "${OUTPUT_DIR}"

CFLAGS="$(pkg-config --cflags libfreenect2 "${opencv_pkg}")"
LIBS="$(pkg-config --libs libfreenect2 "${opencv_pkg}")"

g++ -std=c++17 -O2 -Wall -Wextra \
  ${CFLAGS} \
  "${SOURCE_FILE}" \
  -o "${OUTPUT_DIR}/kinect_sensor_bridge" \
  ${LIBS} \
  -pthread

log "Built ${OUTPUT_DIR}/kinect_sensor_bridge"
