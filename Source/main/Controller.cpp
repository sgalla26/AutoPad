#include "nvs.hpp"
#include "switch2_pro.hpp"
#include "../Controller.h"

#if !CONFIG_BT_CTRL_BLE_MIN_CONN_INTERVAL_ENABLE || !CONFIG_BT_NIMBLE_ENABLED
#error "This build needs NimBLE and short BLE intervals on ESP32-S3."
#endif

static espp::Switch2Pro *pad;
bool startController() {
  static espp::Nvs nvs;
  std::error_code error;
  nvs.init(error);
  if (error) {
    printf("NVS failure: %s\n", error.message().c_str());
    return false;
  }
  static espp::Switch2Pro instance({
      .device_name = "Pro Controller",
      .wake_console_on_boot_enabled = false,
      .log_level = espp::Logger::Verbosity::INFO,
  });
  pad = &instance;
  return pad->init();
}
bool controllerConnected() { return pad->is_connected(); }
bool controllerStreaming() { return pad->is_input_streaming(); }
void wakeController() { pad->wake_console(); }
void sendControllerInput(const espp::switch2::Pro2InputReport &input) {
  pad->set_input_report(input);
}

// Tell initArduino() to keep BLE RAM before setup() starts external NimBLE.
extern "C" bool bleInUse(void) { return true; }
