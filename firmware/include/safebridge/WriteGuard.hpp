#pragma once

#include <cstdint>

namespace safebridge {

enum class WriteDenyReason : uint8_t {
  Allowed = 0,
  BatteryVoltageLow,
  BatteryVoltageHigh,
  BatterySagTooFast,
  AlternatorRippleHigh,
  VehicleMoving,
  SnapshotMissing,
  BoardOverTemp,
  EmissionsDefeatBlocked,
  OdometerRollbackBlocked,
};

enum class WriteOperationClass : uint8_t {
  StandardRepairOrCalibration = 0,  // Includes DPF/EGR/SCR replacement resets, regen, adaptations, coding
  ClusterReplacementMileageSync,    // Legal upward mileage match for replaced/virgin instrument cluster
  EmissionsControlDisable,          // Illegal DPF/EGR/SCR delete or emission DTC masking
};

enum class UiAlertState : uint8_t {
  IdleReady = 0,
  WriteArmed,
  VoltageWarning,
  AbortAlarm,
  EvSleep,
};

struct WriteContext {
  uint32_t vbat_mv;
  uint32_t vbat_sag_mv_per_100ms;
  uint32_t ripple_mv_pp;
  uint16_t vehicle_speed_kmh;
  int16_t board_temp_c;
  bool snapshot_verified;
  uint8_t uds_service_id;
  WriteOperationClass operation_class = WriteOperationClass::StandardRepairOrCalibration;
  uint32_t previous_odometer_km = 0U;
  uint32_t target_odometer_km = 0U;
  uint8_t uds_subfunction = 0x01U;  // For UDS 0x31: 0x01=start (mutating), 0x02=stop (safe abort), 0x03=results (read-only)
};

struct WriteGuardConfig {
  uint32_t min_vbat_mv = 12400U;
  uint32_t max_vbat_mv = 15200U;
  uint32_t max_sag_mv_per_100ms = 300U;
  uint32_t max_ripple_mv_pp = 500U;
  uint16_t max_speed_kmh = 0U;
  int16_t max_board_temp_c = 75;
};

struct GuardDecision {
  WriteDenyReason reason;
  UiAlertState ui_alert;
  bool buzzer_alarm;

  constexpr bool allowed() const { return reason == WriteDenyReason::Allowed; }
};

class WriteGuard {
 public:
  explicit constexpr WriteGuard(WriteGuardConfig cfg = {}) : cfg_(cfg) {}

  GuardDecision evaluate(const WriteContext& ctx) const;
  static bool isMutatingUdsService(uint8_t sid);
  static bool isMutatingUdsService(uint8_t sid, uint8_t subfunction);

 private:
  WriteGuardConfig cfg_;
};

}  // namespace safebridge
