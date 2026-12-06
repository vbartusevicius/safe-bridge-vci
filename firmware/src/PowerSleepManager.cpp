#include "safebridge/PowerSleepManager.hpp"

namespace safebridge {

PowerOutputs PowerSleepManager::update(const PowerInputs& in) {
  const uint32_t idle_elapsed = in.now_ms - in.last_bus_activity_ms;
  const bool keep_awake = in.ignition_kl15_on || in.usb_vbus_present || in.write_or_ota_active ||
                          in.wake_button_pressed || (idle_elapsed < idle_timeout_ms_);

  if (keep_awake) {
    state_ = (in.ignition_kl15_on || in.usb_vbus_present || in.write_or_ota_active ||
              in.wake_button_pressed)
                 ? PowerState::Active
                 : PowerState::IdlePendingSleep;
    return {true, true, true, false, false};
  }

  state_ = PowerState::EvDeepSleep;
  return {false, false, false, true, true};
}

}  // namespace safebridge
