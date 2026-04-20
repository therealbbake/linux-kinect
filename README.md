# linux-kinect

Linux installer and helper scripts for building `libfreenect2` on a Linux device so you can interact with an Xbox Kinect v2 sensor, validate the sensor feed, and optionally expose the Kinect color stream as a virtual webcam.

## What this project does

- Installs the build/runtime dependencies needed for `libfreenect2`
- Downloads either the upstream project or the webcam-enabled fork
- Builds and installs the binaries with CMake
- Installs Kinect v2 udev rules
- Provides a verification helper based on `Protonect`
- Provides a webcam launcher that uses `v4l2loopback` and the fork's `Kinect_Webcam` example

## Requirements

- Linux device with USB 3.0 support
- Xbox Kinect v2 sensor plus the required external power adapter
- `sudo` access on the Linux device
- Internet access during installation

## Get The Repo

Clone the repository onto the Linux host:

```bash
git clone https://github.com/therealbbake/linux-kinect.git
cd linux-kinect
```

If you want the default branch explicitly:

```bash
git clone --branch main https://github.com/therealbbake/linux-kinect.git
cd linux-kinect
```

## Quick start

After cloning the repo and changing into the project directory:

Core driver install:

```bash
./install_kinect2.sh
```

Install with webcam support:

```bash
./install_kinect2.sh --with-webcam
```

Install with webcam support plus the browser-hosted web UI dependencies:

```bash
./install_kinect2.sh --with-webcam --with-webui
```

Install the native depth/IR web UI without the virtual webcam bridge:

```bash
./install_kinect2.sh --with-webui
```

Install to a custom prefix:

```bash
./install_kinect2.sh --prefix /usr/local
```

Verify the installation:

```bash
./scripts/verify_kinect2.sh
```

Start the virtual webcam feed:

```bash
./scripts/start_kinect_webcam.sh
```

Run the web UI manually:

```bash
./scripts/start_kinect_webui.sh
```

Install the web UI as a systemd service:

```bash
./scripts/install_webui_service.sh
```

## Notes

- The webcam mode uses the fork at `dedsec995/libfreenect2`.
- The virtual camera helper defaults to `/dev/video10`.
- If you only need RGB/depth access and not a webcam device, the default upstream install is the safer choice.
- The recommended install flow is `git clone`, `cd linux-kinect`, then run the installer mode you want.
- On AlmaLinux 9 and similar EL9 systems, the installer enables `CRB` and `EPEL` automatically. Webcam mode also enables `RPM Fusion Free` because `v4l2loopback` is not typically available from the base AlmaLinux repositories.
- On the EL9 path, the installer disables the optional OpenNI2 driver by default because AlmaLinux 9 package repos commonly provide `OpenNI` but not `OpenNI2`.
- The fork's `Kinect_Webcam` example is hardcoded to `/dev/video10`, so the helper script matches that behavior.
- The web UI now prefers a native `libfreenect2` bridge for color, IR, depth, and registered views, and exposes depth range, bilateral filter, edge-aware filter, registration, and pixel probing in the browser.
- When `--with-webui` is used, the project also builds `native/bin/kinect_sensor_bridge` from `native/kinect_sensor_bridge.cpp`.
