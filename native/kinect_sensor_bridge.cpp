#include <atomic>
#include <chrono>
#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <map>
#include <sstream>
#include <string>
#include <thread>

#include <opencv2/imgcodecs.hpp>
#include <opencv2/imgproc.hpp>

#include <libfreenect2/frame_listener_impl.h>
#include <libfreenect2/libfreenect2.hpp>
#include <libfreenect2/registration.h>

namespace fs = std::filesystem;

namespace {

std::atomic<bool> g_running{true};

void handle_signal(int) {
  g_running = false;
}

struct SensorControl {
  float min_depth_m = 0.5f;
  float max_depth_m = 4.5f;
  bool enable_bilateral = true;
  bool enable_edge_aware = true;
  bool enable_registration = true;
};

struct RuntimeState {
  uint64_t frame_counter = 0;
  uint64_t last_frame_ms = 0;
  double fps_estimate = 0.0;
  bool device_started = false;
  bool registration_available = false;
  int color_width = 1920;
  int color_height = 1080;
  int depth_width = 512;
  int depth_height = 424;
  int ir_width = 512;
  int ir_height = 424;
  std::string serial;
};

std::string json_escape(const std::string &value) {
  std::ostringstream out;
  for (char ch : value) {
    switch (ch) {
      case '\\':
        out << "\\\\";
        break;
      case '"':
        out << "\\\"";
        break;
      case '\n':
        out << "\\n";
        break;
      default:
        out << ch;
    }
  }
  return out.str();
}

uint64_t now_ms() {
  return static_cast<uint64_t>(std::chrono::duration_cast<std::chrono::milliseconds>(
      std::chrono::system_clock::now().time_since_epoch())
      .count());
}

bool parse_bool(const std::string &value) {
  return value == "1" || value == "true" || value == "TRUE" || value == "yes";
}

SensorControl load_control_file(const fs::path &path, const SensorControl &fallback) {
  SensorControl control = fallback;
  std::ifstream input(path);
  if (!input.is_open()) {
    return control;
  }

  std::string line;
  while (std::getline(input, line)) {
    if (line.empty() || line[0] == '#') {
      continue;
    }
    const auto pos = line.find('=');
    if (pos == std::string::npos) {
      continue;
    }
    const std::string key = line.substr(0, pos);
    const std::string value = line.substr(pos + 1);
    if (key == "MIN_DEPTH_M") {
      control.min_depth_m = std::stof(value);
    } else if (key == "MAX_DEPTH_M") {
      control.max_depth_m = std::stof(value);
    } else if (key == "ENABLE_BILATERAL") {
      control.enable_bilateral = parse_bool(value);
    } else if (key == "ENABLE_EDGE_AWARE") {
      control.enable_edge_aware = parse_bool(value);
    } else if (key == "ENABLE_REGISTRATION") {
      control.enable_registration = parse_bool(value);
    }
  }

  if (control.max_depth_m <= control.min_depth_m) {
    control.max_depth_m = control.min_depth_m + 0.5f;
  }

  return control;
}

bool controls_require_restart(const SensorControl &lhs, const SensorControl &rhs) {
  return lhs.enable_bilateral != rhs.enable_bilateral ||
         lhs.enable_edge_aware != rhs.enable_edge_aware;
}

void write_text_atomic(const fs::path &path, const std::string &content) {
  const fs::path tmp_path = path.string() + ".tmp";
  std::ofstream output(tmp_path, std::ios::binary | std::ios::trunc);
  output << content;
  output.close();
  fs::rename(tmp_path, path);
}

void write_binary_atomic(const fs::path &path, const void *data, std::size_t size) {
  const fs::path tmp_path = path.string() + ".tmp";
  std::ofstream output(tmp_path, std::ios::binary | std::ios::trunc);
  output.write(static_cast<const char *>(data), static_cast<std::streamsize>(size));
  output.close();
  fs::rename(tmp_path, path);
}

void write_jpeg_atomic(const fs::path &path, const cv::Mat &image) {
  const fs::path tmp_path = path.string() + ".tmp.jpg";
  cv::imwrite(tmp_path.string(), image);
  fs::rename(tmp_path, path);
}

cv::Mat depth_preview(const libfreenect2::Frame *depth_frame, float min_depth, float max_depth) {
  cv::Mat depth(depth_frame->height, depth_frame->width, CV_32FC1, depth_frame->data);
  cv::Mat clipped;
  cv::max(depth, min_depth, clipped);
  cv::min(clipped, max_depth, clipped);
  clipped = (clipped - min_depth) * (255.0f / (max_depth - min_depth));
  clipped.convertTo(clipped, CV_8UC1);
  cv::Mat colored;
  cv::applyColorMap(clipped, colored, cv::COLORMAP_TURBO);
  return colored;
}

cv::Mat ir_preview(const libfreenect2::Frame *ir_frame) {
  cv::Mat ir(ir_frame->height, ir_frame->width, CV_32FC1, ir_frame->data);
  double min_value = 0.0;
  double max_value = 0.0;
  cv::minMaxLoc(ir, &min_value, &max_value);
  if (max_value <= min_value) {
    max_value = min_value + 1.0;
  }
  cv::Mat scaled;
  ir.convertTo(scaled, CV_8UC1, 255.0 / (max_value - min_value), -min_value * 255.0 / (max_value - min_value));
  cv::Mat colored;
  cv::applyColorMap(scaled, colored, cv::COLORMAP_BONE);
  return colored;
}

cv::Mat color_preview(const libfreenect2::Frame *rgb_frame) {
  cv::Mat color_bgra(rgb_frame->height, rgb_frame->width, CV_8UC4, rgb_frame->data);
  cv::Mat color_bgr;
  cv::cvtColor(color_bgra, color_bgr, cv::COLOR_BGRA2BGR);
  return color_bgr;
}

cv::Mat registered_preview(libfreenect2::Registration &registration,
                           const libfreenect2::Frame *rgb_frame,
                           const libfreenect2::Frame *depth_frame) {
  libfreenect2::Frame undistorted(512, 424, 4);
  libfreenect2::Frame registered(512, 424, 4);
  registration.apply(rgb_frame, depth_frame, &undistorted, &registered);
  cv::Mat registered_bgra(registered.height, registered.width, CV_8UC4, registered.data);
  cv::Mat registered_bgr;
  cv::cvtColor(registered_bgra, registered_bgr, cv::COLOR_BGRA2BGR);
  return registered_bgr;
}

void write_status(const fs::path &status_path, const RuntimeState &state, const SensorControl &control) {
  std::ostringstream json;
  json << "{\n"
       << "  \"device_started\": " << (state.device_started ? "true" : "false") << ",\n"
       << "  \"registration_available\": " << (state.registration_available ? "true" : "false") << ",\n"
       << "  \"frame_counter\": " << state.frame_counter << ",\n"
       << "  \"last_frame_ms\": " << state.last_frame_ms << ",\n"
       << "  \"fps_estimate\": " << std::fixed << std::setprecision(2) << state.fps_estimate << ",\n"
       << "  \"serial\": \"" << json_escape(state.serial) << "\",\n"
       << "  \"frames\": {\n"
       << "    \"color\": {\"width\": " << state.color_width << ", \"height\": " << state.color_height << "},\n"
       << "    \"depth\": {\"width\": " << state.depth_width << ", \"height\": " << state.depth_height << "},\n"
       << "    \"ir\": {\"width\": " << state.ir_width << ", \"height\": " << state.ir_height << "}\n"
       << "  },\n"
       << "  \"control\": {\n"
       << "    \"min_depth_m\": " << control.min_depth_m << ",\n"
       << "    \"max_depth_m\": " << control.max_depth_m << ",\n"
       << "    \"enable_bilateral\": " << (control.enable_bilateral ? "true" : "false") << ",\n"
       << "    \"enable_edge_aware\": " << (control.enable_edge_aware ? "true" : "false") << ",\n"
       << "    \"enable_registration\": " << (control.enable_registration ? "true" : "false") << "\n"
       << "  }\n"
       << "}\n";
  write_text_atomic(status_path, json.str());
}

void ensure_default_control(const fs::path &control_path, const SensorControl &control) {
  if (fs::exists(control_path)) {
    return;
  }
  std::ostringstream content;
  content << "MIN_DEPTH_M=" << control.min_depth_m << '\n'
          << "MAX_DEPTH_M=" << control.max_depth_m << '\n'
          << "ENABLE_BILATERAL=" << (control.enable_bilateral ? 1 : 0) << '\n'
          << "ENABLE_EDGE_AWARE=" << (control.enable_edge_aware ? 1 : 0) << '\n'
          << "ENABLE_REGISTRATION=" << (control.enable_registration ? 1 : 0) << '\n';
  write_text_atomic(control_path, content.str());
}

}  // namespace

int main(int argc, char **argv) {
  fs::path output_dir = "runtime/streams";
  fs::path control_file = "runtime/sensor-control.env";
  fs::path status_file = "runtime/sensor-status.json";

  for (int index = 1; index < argc; ++index) {
    const std::string arg = argv[index];
    if (arg == "--output-dir" && index + 1 < argc) {
      output_dir = argv[++index];
    } else if (arg == "--control-file" && index + 1 < argc) {
      control_file = argv[++index];
    } else if (arg == "--status-file" && index + 1 < argc) {
      status_file = argv[++index];
    } else {
      std::cerr << "Unknown argument: " << arg << std::endl;
      return 1;
    }
  }

  fs::create_directories(output_dir);
  fs::create_directories(control_file.parent_path());
  fs::create_directories(status_file.parent_path());

  std::signal(SIGINT, handle_signal);
  std::signal(SIGTERM, handle_signal);

  SensorControl control;
  ensure_default_control(control_file, control);

  libfreenect2::Freenect2 freenect2;
  if (freenect2.enumerateDevices() == 0) {
    std::cerr << "No Kinect device detected." << std::endl;
    return 2;
  }

  RuntimeState runtime;
  runtime.serial = freenect2.getDefaultDeviceSerialNumber();

  libfreenect2::Freenect2Device *device = freenect2.openDevice(runtime.serial);
  if (device == nullptr) {
    std::cerr << "Failed to open Kinect device." << std::endl;
    return 3;
  }

  libfreenect2::SyncMultiFrameListener listener(
      libfreenect2::Frame::Color | libfreenect2::Frame::Ir | libfreenect2::Frame::Depth);
  device->setColorFrameListener(&listener);
  device->setIrAndDepthFrameListener(&listener);

  libfreenect2::Freenect2Device::Config device_config;
  device_config.EnableBilateralFilter = control.enable_bilateral;
  device_config.EnableEdgeAwareFilter = control.enable_edge_aware;
  device->setConfiguration(device_config);

  if (!device->start()) {
    std::cerr << "Failed to start Kinect streams." << std::endl;
    device->close();
    return 4;
  }

  runtime.device_started = true;
  runtime.registration_available = true;

  libfreenect2::Registration registration(
      device->getIrCameraParams(), device->getColorCameraParams());

  auto last_frame_time = std::chrono::steady_clock::now();
  auto last_control_check = std::chrono::steady_clock::now();

  while (g_running.load()) {
    const auto now = std::chrono::steady_clock::now();
    if (now - last_control_check > std::chrono::milliseconds(500)) {
      const SensorControl updated = load_control_file(control_file, control);
      if (controls_require_restart(updated, control)) {
        device->stop();
        device_config.EnableBilateralFilter = updated.enable_bilateral;
        device_config.EnableEdgeAwareFilter = updated.enable_edge_aware;
        device->setConfiguration(device_config);
        if (!device->start()) {
          std::cerr << "Failed to restart Kinect streams after control update." << std::endl;
          break;
        }
      }
      control = updated;
      last_control_check = now;
    }

    libfreenect2::FrameMap frames;
    if (!listener.waitForNewFrame(frames, 1000)) {
      runtime.device_started = true;
      write_status(status_file, runtime, control);
      continue;
    }

    const auto *rgb = frames[libfreenect2::Frame::Color];
    const auto *ir = frames[libfreenect2::Frame::Ir];
    const auto *depth = frames[libfreenect2::Frame::Depth];

    runtime.color_width = rgb->width;
    runtime.color_height = rgb->height;
    runtime.depth_width = depth->width;
    runtime.depth_height = depth->height;
    runtime.ir_width = ir->width;
    runtime.ir_height = ir->height;
    runtime.frame_counter += 1;
    runtime.last_frame_ms = now_ms();

    const auto elapsed = std::chrono::duration_cast<std::chrono::milliseconds>(now - last_frame_time).count();
    if (elapsed > 0) {
      runtime.fps_estimate = 1000.0 / static_cast<double>(elapsed);
    }
    last_frame_time = now;

    const cv::Mat color = color_preview(rgb);
    const cv::Mat ir_view = ir_preview(ir);
    const cv::Mat depth_view = depth_preview(depth, control.min_depth_m, control.max_depth_m);

    write_jpeg_atomic(output_dir / "color.jpg", color);
    write_jpeg_atomic(output_dir / "ir.jpg", ir_view);
    write_jpeg_atomic(output_dir / "depth.jpg", depth_view);
    write_binary_atomic(output_dir / "depth.raw", depth->data,
                        static_cast<std::size_t>(depth->width * depth->height * sizeof(float)));
    write_binary_atomic(output_dir / "ir.raw", ir->data,
                        static_cast<std::size_t>(ir->width * ir->height * sizeof(float)));

    if (control.enable_registration) {
      const cv::Mat registered = registered_preview(registration, rgb, depth);
      write_jpeg_atomic(output_dir / "registered.jpg", registered);
    }

    write_status(status_file, runtime, control);
    listener.release(frames);
  }

  device->stop();
  device->close();
  runtime.device_started = false;
  write_status(status_file, runtime, control);
  return 0;
}
