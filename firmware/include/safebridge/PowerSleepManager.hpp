#pragma once

#include <cstdint>

namespace safebridge {

enum class PowerState : uint8_t {
  Active = 0,
  IdlePendingSleep,
  EvDeepSleep,
};

struct PowerInputs {
  uint32_t now_ms;
  uint32_t last_bus_activity_ms;
  bool ignition_kl15_on;
  bool usb_vbus_present;
  bool write_or_ota_active;
  bool wake_button_pressed;
};

struct PowerOutputs {
  bool main_5v_buck_en;
  bool vbat_div_en;
  bool esp_pwr_en;  // active-low on Q3 P-MOSFET (true = powered ON logically)
  bool can_standby;
  bool kline_lline_sleep;
};

class PowerSleepManager {
 public:
  static constexpr uint32_t kDefaultIdleTimeoutMs = 30000U;  // 30 s idle -> EV-safe <0.5 mA sleep

  explicit constexpr PowerSleepManager(uint32_t idle_timeout_ms = kDefaultIdleTimeoutMs)
      : idle_timeout_ms_(idle_timeout_ms) {}

  PowerOutputs update(const PowerInputs& in);
  PowerState state() const { return state_; }

 private:
  uint32_t idle_timeout_ms_;
  PowerState state_ = PowerState::Active;
};

}  // namespace safebridge
