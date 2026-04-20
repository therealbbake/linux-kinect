#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck disable=SC1091
source "${SCRIPT_DIR}/common.sh"

PREFIX="${1:-/usr/local}"
VIDEO_DEVICE="/dev/video10"
WEBCAM_BIN="${PREFIX}/bin/Kinect_Webcam"

[[ -x "${WEBCAM_BIN}" ]] || die "Kinect_Webcam was not found at ${WEBCAM_BIN}. Reinstall with --with-webcam."

if [[ ! -e "${VIDEO_DEVICE}" ]]; then
  log "Loading v4l2loopback for ${VIDEO_DEVICE}"
  sudo modprobe v4l2loopback video_nr="${VIDEO_DEVICE#/dev/video}" card_label="Kinect2 Webcam" exclusive_caps=1
fi

cat <<EOF
Starting Kinect webcam bridge.

Video device:
  ${VIDEO_DEVICE}

If your application asks for a webcam, choose:
  ${VIDEO_DEVICE}
EOF

exec "${WEBCAM_BIN}"
