#!/usr/bin/env python3

import atexit
import json
import os
import shutil
import signal
import struct
import subprocess
import threading
import time
from pathlib import Path

from flask import Flask, Response, jsonify, render_template_string, request


APP_DIR = Path(__file__).resolve().parent
PROJECT_DIR = APP_DIR.parents[1]
LOG_DIR = PROJECT_DIR / "logs"
SNAPSHOT_DIR = PROJECT_DIR / "snapshots"
RUNTIME_DIR = PROJECT_DIR / "runtime"
STREAM_DIR = RUNTIME_DIR / "streams"

HOST = os.environ.get("KINECT_HOST", "0.0.0.0")
PORT = int(os.environ.get("KINECT_PORT", "8080"))
VIDEO_DEVICE = os.environ.get("KINECT_VIDEO_DEVICE", "/dev/video10")
WEBCAM_BIN = os.environ.get("KINECT_WEBCAM_BIN", "/usr/local/bin/Kinect_Webcam")
SENSOR_BRIDGE_BIN = os.environ.get(
  "KINECT_SENSOR_BRIDGE_BIN",
  str(PROJECT_DIR / "native/bin/kinect_sensor_bridge"),
)
SENSOR_CONTROL_FILE = RUNTIME_DIR / "sensor-control.env"
SENSOR_STATUS_FILE = RUNTIME_DIR / "sensor-status.json"

DEFAULT_SENSOR_CONTROL = {
  "MIN_DEPTH_M": "0.5",
  "MAX_DEPTH_M": "4.5",
  "ENABLE_BILATERAL": "1",
  "ENABLE_EDGE_AWARE": "1",
  "ENABLE_REGISTRATION": "1",
}
STREAM_MODES = ("color", "ir", "depth", "registered")

LOG_DIR.mkdir(parents=True, exist_ok=True)
SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
STREAM_DIR.mkdir(parents=True, exist_ok=True)
RUNTIME_DIR.mkdir(parents=True, exist_ok=True)

app = Flask(__name__)


HTML_PAGE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Kinect Web UI</title>
  <style>
    :root {
      --bg: #0a1217;
      --surface: rgba(20, 31, 39, 0.92);
      --surface-2: rgba(28, 43, 54, 0.92);
      --line: rgba(160, 196, 212, 0.16);
      --text: #eef8ff;
      --muted: #9db4c2;
      --accent: #48c6ff;
      --ok: #5fe08d;
      --warn: #ffbe62;
      --bad: #ff7676;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: "Avenir Next", "Segoe UI", sans-serif;
      color: var(--text);
      min-height: 100vh;
      background:
        radial-gradient(circle at top left, rgba(72, 198, 255, 0.18), transparent 28%),
        radial-gradient(circle at bottom right, rgba(95, 224, 141, 0.12), transparent 22%),
        linear-gradient(180deg, #081015, #10202a 60%, #091219);
    }
    .page {
      width: min(1240px, calc(100vw - 28px));
      margin: 18px auto;
      display: grid;
      grid-template-columns: minmax(0, 1.75fr) minmax(320px, 0.95fr);
      gap: 18px;
    }
    .panel {
      background: var(--surface);
      border: 1px solid var(--line);
      border-radius: 22px;
      box-shadow: 0 24px 70px rgba(0, 0, 0, 0.24);
      overflow: hidden;
      backdrop-filter: blur(10px);
    }
    .pad {
      padding: 18px 20px;
    }
    .hero {
      display: flex;
      justify-content: space-between;
      gap: 16px;
      align-items: flex-start;
    }
    h1, h2, h3 {
      margin: 0;
      letter-spacing: 0.02em;
    }
    h1 { font-size: 1.6rem; }
    h2 {
      font-size: 0.98rem;
      font-weight: 500;
      color: var(--muted);
      margin-top: 6px;
    }
    h3 {
      font-size: 1rem;
      margin-bottom: 12px;
    }
    .status-pill {
      display: inline-flex;
      align-items: center;
      gap: 10px;
      padding: 10px 14px;
      border-radius: 999px;
      background: rgba(28, 43, 54, 0.96);
      color: var(--muted);
      border: 1px solid var(--line);
      white-space: nowrap;
    }
    .dot {
      width: 12px;
      height: 12px;
      border-radius: 999px;
      background: var(--warn);
      box-shadow: 0 0 0 4px rgba(255, 190, 98, 0.12);
    }
    .dot.ok {
      background: var(--ok);
      box-shadow: 0 0 0 4px rgba(95, 224, 141, 0.12);
    }
    .dot.bad {
      background: var(--bad);
      box-shadow: 0 0 0 4px rgba(255, 118, 118, 0.14);
    }
    .stream-shell {
      padding: 0 20px 20px;
    }
    .stream-toolbar {
      display: flex;
      flex-wrap: wrap;
      gap: 12px;
      align-items: center;
      margin-bottom: 14px;
    }
    .stream-toolbar select, .stream-toolbar button, .stream-toolbar input {
      border: 0;
      border-radius: 14px;
      font: inherit;
    }
    select, input[type="number"] {
      padding: 11px 12px;
      background: var(--surface-2);
      color: var(--text);
      border: 1px solid var(--line);
    }
    button {
      padding: 11px 14px;
      border: 0;
      border-radius: 14px;
      cursor: pointer;
      font: inherit;
      font-weight: 700;
      background: linear-gradient(135deg, #7cd8ff, #48c6ff);
      color: #06222d;
    }
    button.alt {
      background: #243745;
      color: var(--text);
    }
    button.warn {
      background: linear-gradient(135deg, #ffd37f, #ffbe62);
      color: #2b1700;
    }
    button.bad {
      background: linear-gradient(135deg, #ffb0b0, #ff7676);
      color: #340a0a;
    }
    .stream-frame {
      position: relative;
      border-radius: 20px;
      overflow: hidden;
      border: 1px solid var(--line);
      background: #020608;
    }
    .stream-frame img {
      display: block;
      width: 100%;
      min-height: 360px;
      object-fit: contain;
      background: #020608;
    }
    .stream-note {
      position: absolute;
      left: 14px;
      bottom: 12px;
      padding: 8px 12px;
      border-radius: 999px;
      background: rgba(8, 16, 21, 0.72);
      color: var(--muted);
      font-size: 0.85rem;
      border: 1px solid rgba(157, 180, 194, 0.14);
    }
    .sidebar {
      display: grid;
      gap: 18px;
    }
    .grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 12px;
    }
    .card {
      padding: 14px;
      border-radius: 16px;
      background: var(--surface-2);
      border: 1px solid rgba(160, 196, 212, 0.08);
    }
    .label {
      font-size: 0.8rem;
      color: var(--muted);
      margin-bottom: 6px;
    }
    .value {
      font-weight: 700;
      word-break: break-word;
    }
    .control-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 12px;
    }
    .stack {
      display: grid;
      gap: 12px;
    }
    .field {
      display: grid;
      gap: 6px;
    }
    .field label {
      color: var(--muted);
      font-size: 0.9rem;
    }
    .checkbox {
      display: flex;
      align-items: center;
      gap: 10px;
      color: var(--text);
    }
    .message {
      min-height: 1.2rem;
      color: var(--muted);
      margin-top: 14px;
    }
    @media (max-width: 1040px) {
      .page { grid-template-columns: 1fr; }
    }
  </style>
</head>
<body>
  <div class="page">
    <section class="panel">
      <div class="pad hero">
        <div>
          <h1>Kinect Control Surface</h1>
          <h2>Direct libfreenect2 color, IR, depth, and registered streams with live device controls</h2>
        </div>
        <div class="status-pill">
          <span id="sensor-dot" class="dot"></span>
          <span id="sensor-text">Checking Kinect sensor...</span>
        </div>
      </div>
      <div class="stream-shell">
        <div class="stream-toolbar">
          <select id="mode-select">
            <option value="color">Color</option>
            <option value="ir">IR</option>
            <option value="depth">Depth</option>
            <option value="registered">Registered</option>
          </select>
          <label class="checkbox">
            <input id="mirror-stream" type="checkbox">
            Mirror preview
          </label>
          <button onclick="saveSnapshot()">Save Snapshot</button>
          <button class="alt" onclick="sensorAction('restart')">Restart Sensor</button>
        </div>
        <div class="stream-frame">
          <img id="stream-image" src="/stream.mjpg?mode=color" alt="Kinect stream">
          <div class="stream-note" id="stream-note">Click depth or IR frames to inspect a pixel value.</div>
        </div>
        <div class="message" id="message"></div>
      </div>
    </section>
    <aside class="sidebar">
      <section class="panel pad">
        <h3>Health</h3>
        <div class="grid">
          <div class="card"><div class="label">USB Sensor</div><div id="usb" class="value">-</div></div>
          <div class="card"><div class="label">Sensor Bridge</div><div id="sensor-bridge" class="value">-</div></div>
          <div class="card"><div class="label">Webcam Bridge</div><div id="webcam-bridge" class="value">-</div></div>
          <div class="card"><div class="label">Video Device</div><div id="video-device" class="value">-</div></div>
          <div class="card"><div class="label">Frame Counter</div><div id="frame-counter" class="value">-</div></div>
          <div class="card"><div class="label">FPS</div><div id="fps" class="value">-</div></div>
          <div class="card"><div class="label">Snapshots</div><div id="snapshots" class="value">-</div></div>
          <div class="card"><div class="label">Serial</div><div id="serial" class="value">-</div></div>
        </div>
      </section>
      <section class="panel pad">
        <h3>Sensor Controls</h3>
        <div class="control-grid">
          <button onclick="sensorAction('start')">Start Sensor</button>
          <button class="bad" onclick="sensorAction('stop')">Stop Sensor</button>
          <button class="alt" onclick="webcamAction('start')">Start Webcam Mirror</button>
          <button class="alt" onclick="webcamAction('stop')">Stop Webcam Mirror</button>
        </div>
        <div class="stack" style="margin-top: 14px;">
          <div class="field">
            <label for="min-depth">Minimum depth (m)</label>
            <input id="min-depth" type="number" min="0.1" max="10" step="0.1" value="0.5">
          </div>
          <div class="field">
            <label for="max-depth">Maximum depth (m)</label>
            <input id="max-depth" type="number" min="0.5" max="12" step="0.1" value="4.5">
          </div>
          <label class="checkbox">
            <input id="bilateral-filter" type="checkbox" checked>
            Enable bilateral filter
          </label>
          <label class="checkbox">
            <input id="edge-aware-filter" type="checkbox" checked>
            Enable edge-aware filter
          </label>
          <label class="checkbox">
            <input id="registration-toggle" type="checkbox" checked>
            Generate registered color/depth view
          </label>
          <button class="warn" onclick="saveSensorControl()">Apply Sensor Settings</button>
        </div>
      </section>
      <section class="panel pad">
        <h3>Pixel Probe</h3>
        <div class="grid">
          <div class="card"><div class="label">Mode</div><div id="probe-mode" class="value">-</div></div>
          <div class="card"><div class="label">Pixel</div><div id="probe-pixel" class="value">-</div></div>
          <div class="card"><div class="label">Value</div><div id="probe-value" class="value">-</div></div>
          <div class="card"><div class="label">Units</div><div id="probe-units" class="value">-</div></div>
        </div>
      </section>
    </aside>
  </div>
  <script>
    const imageEl = document.getElementById('stream-image');
    const modeEl = document.getElementById('mode-select');

    function setMessage(message) {
      document.getElementById('message').textContent = message;
    }

    function updateStream() {
      const mode = modeEl.value;
      imageEl.src = '/stream.mjpg?mode=' + encodeURIComponent(mode) + '&t=' + Date.now();
      document.getElementById('stream-note').textContent =
        mode === 'depth' || mode === 'ir'
          ? 'Click the image to inspect a pixel value.'
          : 'Previewing ' + mode + ' frames.';
    }

    modeEl.addEventListener('change', updateStream);

    document.getElementById('mirror-stream').addEventListener('change', (event) => {
      imageEl.style.transform = event.target.checked ? 'scaleX(-1)' : 'none';
    });

    imageEl.addEventListener('click', async (event) => {
      const mode = modeEl.value;
      if (mode !== 'depth' && mode !== 'ir') {
        setMessage('Pixel probing is available on depth and IR views.');
        return;
      }
      const rect = imageEl.getBoundingClientRect();
      const x = Math.max(0, Math.floor(((event.clientX - rect.left) / rect.width) * imageEl.naturalWidth));
      const y = Math.max(0, Math.floor(((event.clientY - rect.top) / rect.height) * imageEl.naturalHeight));
      const response = await fetch('/api/query/value', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ mode, x, y })
      });
      const data = await response.json();
      if (!response.ok) {
        setMessage(data.error || 'Pixel query failed.');
        return;
      }
      document.getElementById('probe-mode').textContent = data.mode;
      document.getElementById('probe-pixel').textContent = data.x + ', ' + data.y;
      document.getElementById('probe-value').textContent = data.value.toFixed(4);
      document.getElementById('probe-units').textContent = data.units;
      setMessage('Pixel probe updated.');
    });

    async function fetchStatus() {
      const response = await fetch('/api/status');
      const data = await response.json();
      const sensorHealthy = data.sensor_bridge_running && data.sensor_status.device_started;
      const sensorDot = document.getElementById('sensor-dot');
      sensorDot.className = 'dot ' + (sensorHealthy ? 'ok' : (data.usb_detected ? '' : 'bad'));
      document.getElementById('sensor-text').textContent = sensorHealthy ? 'Sensor active' : 'Sensor inactive';
      document.getElementById('usb').textContent = data.usb_detected ? 'Detected' : 'Not detected';
      document.getElementById('sensor-bridge').textContent = data.sensor_bridge_running ? 'Running' : 'Stopped';
      document.getElementById('webcam-bridge').textContent = data.webcam_bridge_running ? 'Running' : 'Stopped';
      document.getElementById('video-device').textContent = data.video_device_exists ? data.video_device : 'Missing';
      document.getElementById('frame-counter').textContent = String(data.sensor_status.frame_counter || 0);
      document.getElementById('fps').textContent = Number(data.sensor_status.fps_estimate || 0).toFixed(2);
      document.getElementById('snapshots').textContent = String(data.snapshot_count);
      document.getElementById('serial').textContent = data.sensor_status.serial || '-';

      const control = data.sensor_status.control || {};
      document.getElementById('min-depth').value = control.min_depth_m ?? 0.5;
      document.getElementById('max-depth').value = control.max_depth_m ?? 4.5;
      document.getElementById('bilateral-filter').checked = !!control.enable_bilateral;
      document.getElementById('edge-aware-filter').checked = !!control.enable_edge_aware;
      document.getElementById('registration-toggle').checked = !!control.enable_registration;

      if (!data.available_modes.includes(modeEl.value)) {
        modeEl.value = data.available_modes[0] || 'color';
        updateStream();
      }
    }

    async function sensorAction(action) {
      const response = await fetch('/api/sensor/' + action, { method: 'POST' });
      const data = await response.json();
      setMessage(data.message || data.error || 'Request finished.');
      fetchStatus();
    }

    async function webcamAction(action) {
      const response = await fetch('/api/webcam/' + action, { method: 'POST' });
      const data = await response.json();
      setMessage(data.message || data.error || 'Request finished.');
      fetchStatus();
    }

    async function saveSensorControl() {
      const payload = {
        min_depth_m: Number(document.getElementById('min-depth').value),
        max_depth_m: Number(document.getElementById('max-depth').value),
        enable_bilateral: document.getElementById('bilateral-filter').checked,
        enable_edge_aware: document.getElementById('edge-aware-filter').checked,
        enable_registration: document.getElementById('registration-toggle').checked
      };
      const response = await fetch('/api/sensor/control', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      const data = await response.json();
      setMessage(data.message || data.error || 'Sensor settings updated.');
      fetchStatus();
    }

    async function saveSnapshot() {
      const response = await fetch('/api/snapshot', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ mode: modeEl.value })
      });
      const data = await response.json();
      setMessage(data.message || data.error || 'Snapshot requested.');
      fetchStatus();
    }

    updateStream();
    fetchStatus();
    setInterval(fetchStatus, 3000);
  </script>
</body>
</html>
"""


def ensure_control_file() -> None:
  if SENSOR_CONTROL_FILE.exists():
    return
  write_control(DEFAULT_SENSOR_CONTROL)


def read_control() -> dict[str, str]:
  control = dict(DEFAULT_SENSOR_CONTROL)
  if not SENSOR_CONTROL_FILE.exists():
    return control
  for line in SENSOR_CONTROL_FILE.read_text().splitlines():
    if not line or line.startswith("#") or "=" not in line:
      continue
    key, value = line.split("=", 1)
    control[key.strip()] = value.strip()
  return control


def write_control(values: dict[str, str]) -> None:
  lines = [f"{key}={values[key]}" for key in sorted(values.keys())]
  tmp_path = SENSOR_CONTROL_FILE.with_suffix(".tmp")
  tmp_path.write_text("\n".join(lines) + "\n")
  tmp_path.replace(SENSOR_CONTROL_FILE)


def sensor_control_from_status() -> dict[str, object]:
  control = read_control()
  return {
    "min_depth_m": float(control.get("MIN_DEPTH_M", "0.5")),
    "max_depth_m": float(control.get("MAX_DEPTH_M", "4.5")),
    "enable_bilateral": control.get("ENABLE_BILATERAL", "1") == "1",
    "enable_edge_aware": control.get("ENABLE_EDGE_AWARE", "1") == "1",
    "enable_registration": control.get("ENABLE_REGISTRATION", "1") == "1",
  }


class ManagedProcess:
  def __init__(self, name: str, command: list[str], log_path: Path):
    self.name = name
    self.command = command
    self.log_path = log_path
    self.lock = threading.Lock()
    self.process = None
    self.log_handle = None

  def running(self) -> bool:
    with self.lock:
      return self.process is not None and self.process.poll() is None

  def start(self) -> tuple[bool, str]:
    with self.lock:
      if self.process is not None and self.process.poll() is None:
        return True, f"{self.name} is already running."
      if not Path(self.command[0]).exists():
        return False, f"Required binary not found: {self.command[0]}"
      self.log_handle = open(self.log_path, "ab")
      self.process = subprocess.Popen(
        self.command,
        stdout=self.log_handle,
        stderr=subprocess.STDOUT,
        cwd=str(PROJECT_DIR),
      )
      time.sleep(1.0)
      if self.process.poll() is not None:
        self._close_log_handle()
        return False, f"{self.name} exited immediately. Check {self.log_path}."
      return True, f"{self.name} started."

  def stop(self) -> tuple[bool, str]:
    with self.lock:
      if self.process is None or self.process.poll() is not None:
        return True, f"{self.name} is not running."
      self.process.terminate()
      try:
        self.process.wait(timeout=5)
      except subprocess.TimeoutExpired:
        self.process.kill()
      self.process = None
      self._close_log_handle()
      return True, f"{self.name} stopped."

  def restart(self) -> tuple[bool, str]:
    self.stop()
    return self.start()

  def _close_log_handle(self) -> None:
    if self.log_handle is not None:
      self.log_handle.close()
      self.log_handle = None


ensure_control_file()

sensor_manager = ManagedProcess(
  "kinect sensor bridge",
  [
    SENSOR_BRIDGE_BIN,
    "--output-dir",
    str(STREAM_DIR),
    "--control-file",
    str(SENSOR_CONTROL_FILE),
    "--status-file",
    str(SENSOR_STATUS_FILE),
  ],
  LOG_DIR / "kinect_sensor_bridge.log",
)

webcam_manager = ManagedProcess(
  "kinect webcam bridge",
  [WEBCAM_BIN],
  LOG_DIR / "kinect_webcam.log",
)


def read_sensor_status() -> dict[str, object]:
  if not SENSOR_STATUS_FILE.exists():
    return {"control": sensor_control_from_status()}
  try:
    data = json.loads(SENSOR_STATUS_FILE.read_text())
  except json.JSONDecodeError:
    data = {}
  data.setdefault("control", sensor_control_from_status())
  return data


def available_modes(sensor_status: dict[str, object]) -> list[str]:
  modes = [mode for mode in STREAM_MODES if (STREAM_DIR / f"{mode}.jpg").exists()]
  control = sensor_status.get("control", {})
  if not control.get("enable_registration", True) and "registered" in modes:
    modes.remove("registered")
  return modes or ["color"]


def usb_detected() -> bool:
  try:
    result = subprocess.run(["lsusb"], capture_output=True, text=True, check=False)
  except FileNotFoundError:
    return False
  output = result.stdout.lower()
  return "microsoft" in output or "kinect" in output


def stream_file_path(mode: str) -> Path:
  if mode not in STREAM_MODES:
    mode = "color"
  return STREAM_DIR / f"{mode}.jpg"


def read_float_value(path: Path, width: int, height: int, x: int, y: int) -> float:
  if x < 0 or y < 0 or x >= width or y >= height:
    raise ValueError("Pixel coordinates are outside the frame bounds.")
  with open(path, "rb") as handle:
    handle.seek((y * width + x) * 4)
    raw = handle.read(4)
  if len(raw) != 4:
    raise ValueError("Frame data is incomplete.")
  return struct.unpack("<f", raw)[0]


def snapshot_mode(mode: str) -> Path:
  source = stream_file_path(mode)
  if not source.exists():
    raise FileNotFoundError(f"No {mode} frame is available yet.")
  target = SNAPSHOT_DIR / f"{mode}-{time.strftime('%Y%m%d-%H%M%S')}.jpg"
  shutil.copyfile(source, target)
  return target


def shutdown(*_args) -> None:
  sensor_manager.stop()
  webcam_manager.stop()


atexit.register(shutdown)
signal.signal(signal.SIGTERM, shutdown)
signal.signal(signal.SIGINT, shutdown)


@app.get("/")
def index():
  return render_template_string(HTML_PAGE)


@app.get("/api/status")
def status():
  sensor_status = read_sensor_status()
  return jsonify(
    {
      "usb_detected": usb_detected(),
      "sensor_bridge_running": sensor_manager.running(),
      "sensor_binary_exists": Path(SENSOR_BRIDGE_BIN).exists(),
      "sensor_status": sensor_status,
      "webcam_bridge_running": webcam_manager.running(),
      "webcam_binary_exists": Path(WEBCAM_BIN).exists(),
      "video_device": VIDEO_DEVICE,
      "video_device_exists": Path(VIDEO_DEVICE).exists(),
      "snapshot_count": len(list(SNAPSHOT_DIR.glob("*.jpg"))),
      "available_modes": available_modes(sensor_status),
    }
  )


@app.post("/api/sensor/<action>")
def sensor_action(action: str):
  if action == "start":
    ok, message = sensor_manager.start()
  elif action == "stop":
    ok, message = sensor_manager.stop()
  elif action == "restart":
    ok, message = sensor_manager.restart()
  else:
    return jsonify({"error": f"Unsupported sensor action: {action}"}), 400
  return jsonify({"ok": ok, "message": message}), (200 if ok else 500)


@app.post("/api/webcam/<action>")
def webcam_action(action: str):
  if action == "start":
    ok, message = webcam_manager.start()
  elif action == "stop":
    ok, message = webcam_manager.stop()
  elif action == "restart":
    ok, message = webcam_manager.restart()
  else:
    return jsonify({"error": f"Unsupported webcam action: {action}"}), 400
  return jsonify({"ok": ok, "message": message}), (200 if ok else 500)


@app.post("/api/sensor/control")
def save_sensor_control():
  payload = request.get_json(silent=True) or {}
  min_depth = float(payload.get("min_depth_m", 0.5))
  max_depth = float(payload.get("max_depth_m", 4.5))
  if max_depth <= min_depth:
    return jsonify({"error": "Maximum depth must be greater than minimum depth."}), 400

  control = {
    "MIN_DEPTH_M": f"{min_depth:.2f}",
    "MAX_DEPTH_M": f"{max_depth:.2f}",
    "ENABLE_BILATERAL": "1" if payload.get("enable_bilateral", True) else "0",
    "ENABLE_EDGE_AWARE": "1" if payload.get("enable_edge_aware", True) else "0",
    "ENABLE_REGISTRATION": "1" if payload.get("enable_registration", True) else "0",
  }
  write_control(control)
  return jsonify({"ok": True, "message": "Sensor settings saved. Restart the sensor bridge if filter changes do not apply immediately."})


@app.post("/api/query/value")
def query_value():
  payload = request.get_json(silent=True) or {}
  mode = payload.get("mode", "depth")
  x = int(payload.get("x", 0))
  y = int(payload.get("y", 0))
  status_payload = read_sensor_status()
  frames = status_payload.get("frames", {})

  try:
    if mode == "depth":
      dims = frames.get("depth", {"width": 512, "height": 424})
      value = read_float_value(STREAM_DIR / "depth.raw", int(dims["width"]), int(dims["height"]), x, y)
      return jsonify({"mode": "depth", "x": x, "y": y, "value": value, "units": "meters"})
    if mode == "ir":
      dims = frames.get("ir", {"width": 512, "height": 424})
      value = read_float_value(STREAM_DIR / "ir.raw", int(dims["width"]), int(dims["height"]), x, y)
      return jsonify({"mode": "ir", "x": x, "y": y, "value": value, "units": "intensity"})
  except FileNotFoundError:
    return jsonify({"error": "The requested raw frame is not available yet. Start the sensor bridge and wait for frames."}), 409
  except ValueError as exc:
    return jsonify({"error": str(exc)}), 400
  return jsonify({"error": f"Pixel querying is not supported for mode: {mode}"}), 400


@app.post("/api/snapshot")
def save_snapshot():
  payload = request.get_json(silent=True) or {}
  mode = payload.get("mode", "color")
  try:
    path = snapshot_mode(mode)
  except FileNotFoundError as exc:
    return jsonify({"error": str(exc)}), 409
  return jsonify({"ok": True, "message": f"Saved snapshot to {path}"})


@app.get("/stream.mjpg")
def stream():
  mode = request.args.get("mode", "color")

  def generate():
    path = stream_file_path(mode)
    last_mtime = None
    while True:
      if not path.exists():
        time.sleep(0.2)
        continue
      mtime = path.stat().st_mtime_ns
      if mtime == last_mtime:
        time.sleep(0.05)
        continue
      frame = path.read_bytes()
      last_mtime = mtime
      yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + frame + b"\r\n"

  return Response(generate(), mimetype="multipart/x-mixed-replace; boundary=frame")


if __name__ == "__main__":
  sensor_manager.start()
  app.run(host=HOST, port=PORT, threaded=True)
