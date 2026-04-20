#!/usr/bin/env bash

set -euo pipefail

log() {
  printf '[linux-kinect] %s\n' "$*"
}

warn() {
  printf '[linux-kinect] warning: %s\n' "$*" >&2
}

die() {
  printf '[linux-kinect] error: %s\n' "$*" >&2
  exit 1
}

require_command() {
  command -v "$1" >/dev/null 2>&1 || die "Required command not found: $1"
}

detect_package_manager() {
  if command -v apt-get >/dev/null 2>&1; then
    PACKAGE_MANAGER="apt"
  elif command -v dnf >/dev/null 2>&1; then
    PACKAGE_MANAGER="dnf"
  else
    die "Unsupported Linux distribution. This installer currently supports apt and dnf based systems."
  fi
}

apt_install() {
  sudo apt-get update
  sudo apt-get install -y "$@"
}

dnf_install() {
  sudo dnf install -y "$@"
}

prepare_enterprise_linux_repos() {
  local with_webcam="$1"

  dnf_install dnf-plugins-core epel-release
  sudo dnf config-manager --set-enabled crb

  if [[ "${with_webcam}" -eq 1 ]]; then
    enable_rpmfusion_free
  fi
}

enable_rpmfusion_free() {
  local rpmfusion_release
  rpmfusion_release="https://download1.rpmfusion.org/free/el/rpmfusion-free-release-$(rpm -E %rhel).noarch.rpm"

  if rpm -q rpmfusion-free-release >/dev/null 2>&1; then
    return
  fi

  sudo dnf install -y "${rpmfusion_release}"
}

install_base_packages() {
  if [[ "${PACKAGE_MANAGER}" == "apt" ]]; then
    apt_install \
      build-essential \
      cmake \
      pkg-config \
      curl \
      tar \
      unzip \
      usbutils \
      libusb-1.0-0-dev \
      libglfw3-dev \
      libjpeg-dev \
      libturbojpeg0-dev \
      libpng-dev \
      libgl1-mesa-dev \
      libglu1-mesa-dev \
      mesa-common-dev \
      freeglut3-dev \
      libxrandr-dev \
      libxi-dev \
      libxxf86vm-dev \
      libudev-dev
  else
    dnf_install \
      gcc-c++ \
      cmake \
      pkgconf-pkg-config \
      curl \
      tar \
      unzip \
      usbutils \
      libusb1-devel \
      glfw-devel \
      libjpeg-turbo-devel \
      libpng-devel \
      mesa-libGL-devel \
      mesa-libGLU-devel \
      freeglut-devel \
      libXrandr-devel \
      libXi-devel \
      libXxf86vm-devel \
      systemd-devel
  fi
}

install_optional_gpu_packages() {
  if [[ "${PACKAGE_MANAGER}" == "apt" ]]; then
    sudo apt-get install -y ocl-icd-opencl-dev opencl-headers libopenni2-dev || \
      warn "Some optional GPU/OpenNI packages were unavailable; CPU pipeline can still work."
  else
    sudo dnf install -y ocl-icd-devel opencl-headers || \
      warn "Some optional OpenCL packages were unavailable; CPU pipeline can still work."
  fi
}

install_webcam_packages() {
  if [[ "${PACKAGE_MANAGER}" == "apt" ]]; then
    apt_install \
      libopencv-dev \
      v4l2loopback-dkms \
      v4l2loopback-utils
  else
    dnf_install \
      opencv-devel \
      v4l2loopback
  fi
}

install_webui_packages() {
  if [[ "${PACKAGE_MANAGER}" == "apt" ]]; then
    apt_install \
      python3 \
      python3-flask \
      libopencv-dev \
      python3-opencv \
      v4l-utils
  else
    dnf_install \
      python3 \
      python3-flask \
      opencv-devel \
      python3-opencv \
      v4l-utils
  fi
}

download_and_extract_tarball() {
  local url="$1"
  local archive_path="$2"
  local destination="$3"
  local parent_dir
  local extract_dir

  require_command curl
  require_command tar

  rm -rf "${destination}"
  mkdir -p "$(dirname "${destination}")"

  log "Downloading source archive"
  curl -L --fail --retry 3 -o "${archive_path}" "${url}"

  parent_dir="$(dirname "${destination}")"
  mkdir -p "${parent_dir}"
  extract_dir="$(mktemp -d "${parent_dir}/extract.XXXXXX")"
  tar -xzf "${archive_path}" -C "${extract_dir}"

  local extracted_dir
  extracted_dir="$(find "${extract_dir}" -maxdepth 1 -mindepth 1 -type d | head -n 1)"
  [[ -n "${extracted_dir}" ]] || die "Could not find extracted libfreenect2 directory."

  rm -rf "${destination}"
  mv "${extracted_dir}" "${destination}"
  rm -rf "${extract_dir}"
}

install_udev_rules() {
  local source_dir="$1"
  local candidate=

  if [[ -f "${source_dir}/platform/linux/udev/90-kinect2.rules" ]]; then
    candidate="${source_dir}/platform/linux/udev/90-kinect2.rules"
  elif [[ -f "${source_dir}/platform/linux/udev/90-kinect2.rules.in" ]]; then
    candidate="${source_dir}/platform/linux/udev/90-kinect2.rules.in"
  fi

  if [[ -z "${candidate}" ]]; then
    warn "Could not locate Kinect udev rules in the source tree."
    return
  fi

  log "Installing Kinect udev rules"
  sudo cp "${candidate}" /etc/udev/rules.d/90-kinect2.rules
  sudo udevadm control --reload-rules
  sudo udevadm trigger
}

ensure_runtime_groups() {
  local current_user
  current_user="$(id -un)"

  if getent group video >/dev/null 2>&1; then
    sudo usermod -aG video "${current_user}" || warn "Could not add ${current_user} to video group."
  fi

  if getent group plugdev >/dev/null 2>&1; then
    sudo usermod -aG plugdev "${current_user}" || warn "Could not add ${current_user} to plugdev group."
  fi

  warn "If group membership changed, log out and back in before using the Kinect."
}

configure_v4l2loopback() {
  log "Loading v4l2loopback on /dev/video10"
  sudo modprobe v4l2loopback video_nr=10 card_label="Kinect2 Webcam" exclusive_caps=1 || \
    warn "Could not load v4l2loopback automatically. You may need to install DKMS/kernel headers or reboot."
}

print_next_steps() {
  local prefix="$1"
  local with_webcam="$2"
  local with_webui="${3:-0}"

  cat <<EOF

Installation complete.

Next steps:
  1. Connect the Kinect v2 to a USB 3.0 port and power it externally.
  2. Run: ${prefix}/bin/Protonect
  3. If that works, run: ${SCRIPT_DIR:-.}/scripts/verify_kinect2.sh ${prefix}
EOF

  if [[ "${with_webcam}" -eq 1 ]]; then
    cat <<EOF
  4. Start the webcam bridge: ${SCRIPT_DIR:-.}/scripts/start_kinect_webcam.sh ${prefix}
EOF
  fi

  if [[ "${with_webui}" -eq 1 ]]; then
    cat <<EOF
  5. Start the web UI: ${SCRIPT_DIR:-.}/scripts/start_kinect_webui.sh ${prefix}
EOF
  fi

  cat <<'EOF'

If the Kinect is not detected:
  - Replug the sensor after the udev rule install
  - Confirm `lsusb` shows Microsoft Kinect devices
  - Confirm the Linux host is using a real USB 3.0 controller
EOF
}
