#pragma once

#include <cstdint>

namespace safebridge {

enum class BusMuxMode : uint8_t {
  DefaultTripleCanFd = 0,  // K1=0, K2=0, K3=0 (0 mA coil draw), U13=CAN3, DoIP Act=0
  GmSwCan,                 // K1=0, K2=0, K3=0, U13=SWCAN, DoIP Act=0
  DoipOption1,             // K1=1 (J1.3/11 RX), K2=0, K3=1 (J1.12/13 TX), DoIP Act=1
  DoipOption2,             // K1=0, K2=1 (J1.1/9 RX), K3=1 (J1.12/13 TX), DoIP Act=1
};

struct RelayHardwareState {
  bool k1_doip_opt1;
  bool k2_doip_opt2;
  bool k3_doip_tx;
  bool u13_select_swcan;
  bool doip_act_5v_en;

  constexpr bool operator==(const RelayHardwareState& o) const {
    return k1_doip_opt1 == o.k1_doip_opt1 && k2_doip_opt2 == o.k2_doip_opt2 &&
           k3_doip_tx == o.k3_doip_tx && u13_select_swcan == o.u13_select_swcan &&
           doip_act_5v_en == o.doip_act_5v_en;
  }
};

enum class MuxTransitionStatus : uint8_t {
  Applied = 0,
  SettlingBreakBeforeMake,
  RejectedMutualExclusion,
};

class RelayPinMux {
 public:
  static constexpr uint32_t kBreakBeforeMakeDelayMs = 5U;

  RelayPinMux() = default;

  MuxTransitionStatus requestMode(BusMuxMode target, uint32_t now_ms);
  void tick(uint32_t now_ms);

  BusMuxMode activeMode() const { return active_mode_; }
  bool isSettling() const { return settling_; }
  RelayHardwareState hardwareState() const { return hw_; }

  // Structural safety gate: rejects any state where K1 and K2 would close simultaneously
  static constexpr bool isHardwareStateSafe(const RelayHardwareState& s) {
    return !(s.k1_doip_opt1 && s.k2_doip_opt2);
  }

  static RelayHardwareState stateForMode(BusMuxMode mode);

 private:
  BusMuxMode active_mode_ = BusMuxMode::DefaultTripleCanFd;
  BusMuxMode pending_mode_ = BusMuxMode::DefaultTripleCanFd;
  RelayHardwareState hw_{false, false, false, false, false};
  bool settling_ = false;
  uint32_t settle_deadline_ms_ = 0U;
};

}  // namespace safebridge
