#include "safebridge/WriteGuard.hpp"

namespace safebridge {

bool WriteGuard::isMutatingUdsService(uint8_t sid) {
  return isMutatingUdsService(sid, 0x01U);
}

bool WriteGuard::isMutatingUdsService(uint8_t sid, uint8_t subfunction) {
  switch (sid) {
    case 0x2EU:  // WriteDataByIdentifier
    case 0x34U:  // RequestDownload
    case 0x36U:  // TransferData
    case 0x3DU:  // WriteMemoryByAddress
      return true;
    case 0x31U:  // RoutineControl: only startRoutine (0x01) mutates state; stop (0x02) & requestResults (0x03) are safe while driving
      return subfunction != 0x02U && subfunction != 0x03U;
    default:
      return false;
  }
}

GuardDecision WriteGuard::evaluate(const WriteContext& ctx) const {
  if (!isMutatingUdsService(ctx.uds_service_id, ctx.uds_subfunction)) {
    return {WriteDenyReason::Allowed, UiAlertState::IdleReady, false};
  }
  // Distinguish illegal defeat/rollback from legitimate replacement (DPF/EGR/SCR reset & upward cluster match!)
  if (ctx.operation_class == WriteOperationClass::EmissionsControlDisable) {
    return {WriteDenyReason::EmissionsDefeatBlocked, UiAlertState::AbortAlarm, true};
  }
  if (ctx.operation_class == WriteOperationClass::ClusterReplacementMileageSync &&
      ctx.target_odometer_km < ctx.previous_odometer_km) {
    return {WriteDenyReason::OdometerRollbackBlocked, UiAlertState::AbortAlarm, true};
  }
  if (ctx.vehicle_speed_kmh > cfg_.max_speed_kmh) {
    return {WriteDenyReason::VehicleMoving, UiAlertState::AbortAlarm, true};
  }
  if (ctx.vbat_mv < cfg_.min_vbat_mv) {
    return {WriteDenyReason::BatteryVoltageLow, UiAlertState::AbortAlarm, true};
  }
  if (ctx.vbat_mv > cfg_.max_vbat_mv) {
    return {WriteDenyReason::BatteryVoltageHigh, UiAlertState::AbortAlarm, true};
  }
  if (ctx.vbat_sag_mv_per_100ms > cfg_.max_sag_mv_per_100ms) {
    return {WriteDenyReason::BatterySagTooFast, UiAlertState::AbortAlarm, true};
  }
  if (ctx.ripple_mv_pp > cfg_.max_ripple_mv_pp) {
    return {WriteDenyReason::AlternatorRippleHigh, UiAlertState::VoltageWarning, true};
  }
  if (ctx.board_temp_c > cfg_.max_board_temp_c) {
    return {WriteDenyReason::BoardOverTemp, UiAlertState::AbortAlarm, true};
  }
  if (!ctx.snapshot_verified) {
    return {WriteDenyReason::SnapshotMissing, UiAlertState::VoltageWarning, false};
  }
  return {WriteDenyReason::Allowed, UiAlertState::WriteArmed, false};
}

}  // namespace safebridge
