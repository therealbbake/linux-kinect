#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck disable=SC1091
source "${SCRIPT_DIR}/scripts/common.sh"

WITH_WEBCAM=0
WITH_WEBUI=0
PREFIX="/usr/local"
WORK_DIR="${SCRIPT_DIR}/work"
JOBS="$(getconf _NPROCESSORS_ONLN 2>/dev/null || echo 4)"
BUILD_OPENNI2_DRIVER=1

UPSTREAM_TARBALL="https://github.com/OpenKinect/libfreenect2/archive/refs/heads/master.tar.gz"
WEBCAM_TARBALL="https://github.com/dedsec995/libfreenect2/archive/refs/heads/master.tar.gz"

usage() {
  cat <<'EOF'
Usage: ./install_kinect2.sh [options]

Options:
  --with-webcam         Build the webcam-enabled fork and install webcam deps
  --with-webui          Install packages needed by the browser-based stream UI
  --prefix PATH         Installation prefix (default: /usr/local)
  --work-dir PATH       Build/download workspace (default: ./work)
  --jobs N              Parallel build jobs
  --help                Show this help
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --with-webcam)
      WITH_WEBCAM=1
      shift
      ;;
    --with-webui)
      WITH_WEBUI=1
      shift
      ;;
    --prefix)
      PREFIX="${2:?missing value for --prefix}"
      shift 2
      ;;
    --work-dir)
      WORK_DIR="${2:?missing value for --work-dir}"
      shift 2
      ;;
    --jobs)
      JOBS="${2:?missing value for --jobs}"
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

mkdir -p "${WORK_DIR}"

detect_package_manager

if [[ "${PACKAGE_MANAGER}" == "dnf" ]]; then
  prepare_enterprise_linux_repos "${WITH_WEBCAM}"
  BUILD_OPENNI2_DRIVER=0
  warn "OpenNI2 integration is disabled on the dnf/EL9 path by default because AlmaLinux 9 package repos do not usually provide OpenNI2."
fi

log "Installing required system packages"
install_base_packages
install_optional_gpu_packages

if [[ "${WITH_WEBCAM}" -eq 1 ]]; then
  install_webcam_packages
fi

if [[ "${WITH_WEBUI}" -eq 1 ]]; then
  install_webui_packages
fi

REPO_FLAVOR="upstream"
SOURCE_URL="${UPSTREAM_TARBALL}"
SOURCE_DIR="${WORK_DIR}/libfreenect2-upstream"

if [[ "${WITH_WEBCAM}" -eq 1 ]]; then
  REPO_FLAVOR="webcam-fork"
  SOURCE_URL="${WEBCAM_TARBALL}"
  SOURCE_DIR="${WORK_DIR}/libfreenect2-webcam"
fi

ARCHIVE_PATH="${WORK_DIR}/${REPO_FLAVOR}.tar.gz"
BUILD_DIR="${WORK_DIR}/build-${REPO_FLAVOR}"

download_and_extract_tarball "${SOURCE_URL}" "${ARCHIVE_PATH}" "${SOURCE_DIR}"

log "Configuring CMake (${REPO_FLAVOR})"
cmake_args=(
  -S "${SOURCE_DIR}"
  -B "${BUILD_DIR}"
  -DCMAKE_BUILD_TYPE=Release
  -DCMAKE_INSTALL_PREFIX="${PREFIX}"
  -DBUILD_EXAMPLES=ON
  -DBUILD_OPENNI2_DRIVER="${BUILD_OPENNI2_DRIVER}"
)

if [[ "${WITH_WEBCAM}" -eq 1 ]]; then
  cmake_args+=(-DBUILD_WEBCAM=ON)
fi

cmake "${cmake_args[@]}"

log "Building libfreenect2"
cmake --build "${BUILD_DIR}" --parallel "${JOBS}"

log "Installing binaries into ${PREFIX}"
sudo cmake --install "${BUILD_DIR}"

install_udev_rules "${SOURCE_DIR}"
ensure_runtime_groups

if [[ "${WITH_WEBCAM}" -eq 1 ]]; then
  configure_v4l2loopback
fi

if [[ "${WITH_WEBUI}" -eq 1 ]]; then
  bash "${SCRIPT_DIR}/scripts/build_sensor_bridge.sh" --prefix "${PREFIX}"
fi

print_next_steps "${PREFIX}" "${WITH_WEBCAM}" "${WITH_WEBUI}"
