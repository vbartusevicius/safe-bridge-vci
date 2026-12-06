#include "safebridge/RelayPinMux.hpp"

namespace safebridge {

RelayHardwareState RelayPinMux::stateForMode(BusMuxMode mode) {
  switch (mode) {
    case BusMuxMode::DefaultTripleCanFd:
      return {false, false, false, false, false};
    case BusMuxMode::GmSwCan:
      return {false, false, false, true, false};
    case BusMuxMode::DoipOption1:
      return {true, false, true, false, true};
    case BusMuxMode::DoipOption2:
      return {false, true, true, false, true};
  }
  return {false, false, false, false, false};
}

MuxTransitionStatus RelayPinMux::requestMode(BusMuxMode target, uint32_t now_ms) {
  const RelayHardwareState desired = stateForMode(target);
  if (!isHardwareStateSafe(desired)) {
    return MuxTransitionStatus::RejectedMutualExclusion;
  }
  if (target == active_mode_ && !settling_) {
    return MuxTransitionStatus::Applied;
  }

  // Enforce break-before-make whenever switching between DoIP Option 1 (K1) and Option 2 (K2)
  const bool k_changing = (hw_.k1_doip_opt1 != desired.k1_doip_opt1) ||
                          (hw_.k2_doip_opt2 != desired.k2_doip_opt2) ||
                          (hw_.k3_doip_tx != desired.k3_doip_tx);
  const bool need_break = (hw_.k1_doip_opt1 && desired.k2_doip_opt2) ||
                          (hw_.k2_doip_opt2 && desired.k1_doip_opt1);

  if (need_break) {
    // Drop ALL relays to safe 0 mA NC state first; close target after break-before-make delay
    hw_ = {false, false, false, desired.u13_select_swcan, false};
    pending_mode_ = target;
    settling_ = true;
    settle_deadline_ms_ = now_ms + kBreakBeforeMakeDelayMs;
    return MuxTransitionStatus::SettlingBreakBeforeMake;
  }

  hw_ = desired;
  active_mode_ = target;
  pending_mode_ = target;
  if (k_changing) {
    settling_ = true;
    settle_deadline_ms_ = now_ms + kBreakBeforeMakeDelayMs;
    return MuxTransitionStatus::SettlingBreakBeforeMake;
  }
  settling_ = false;
  return MuxTransitionStatus::Applied;
}

void RelayPinMux::tick(uint32_t now_ms) {
  if (!settling_) {
    return;
  }
  if (static_cast<int32_t>(now_ms - settle_deadline_ms_) < 0) {
    return;
  }
  const RelayHardwareState target_hw = stateForMode(pending_mode_);
  if (isHardwareStateSafe(target_hw)) {
    hw_ = target_hw;
    active_mode_ = pending_mode_;
  }
  settling_ = false;
}

}  // namespace safebridge
