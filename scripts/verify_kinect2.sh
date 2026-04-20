#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck disable=SC1091
source "${SCRIPT_DIR}/common.sh"

PREFIX="${1:-/usr/local}"
PROTONECT="${PREFIX}/bin/Protonect"

require_command lsusb

if ! lsusb | grep -iE 'microsoft|kinect' >/dev/null 2>&1; then
  warn "No Kinect-like USB device was detected by lsusb."
  warn "Make sure the Kinect v2 power adapter is connected and the sensor is on USB 3.0."
else
  log "A Kinect-like USB device is visible on the bus."
fi

[[ -x "${PROTONECT}" ]] || die "Protonect was not found at ${PROTONECT}"

cat <<EOF
Ready to validate the sensor feed.

Run this command on the Linux device with a display attached:
  ${PROTONECT}

Expected result:
  - Color, IR, and depth streams open without immediate failure
  - You see a preview window or stream output from Protonect

If Protonect starts but depth looks unstable, try a different USB 3.0 port/controller.
EOF
