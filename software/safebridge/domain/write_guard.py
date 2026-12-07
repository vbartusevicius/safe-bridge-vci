"""Anti-Brick WriteGuard & Precondition Evaluator mirroring firmware/src/WriteGuard.cpp."""

from __future__ import annotations

from dataclasses import dataclass

from safebridge.domain.models import (
    PreconditionCheckResult,
    SecurityGate,
    VehicleTelemetry,
    WorkflowDefinition,
    WriteOperationClass,
)


@dataclass(frozen=True)
class WriteGuardPolicy:
    min_vbat_mv: int = 12400
    max_vbat_mv: int = 15200
    max_sag_mv_per_100ms: int = 300
    max_ripple_mv_pp: int = 500
    max_board_temp_c: int = 75


@dataclass(frozen=True)
class WriteEvaluation:
    allowed: bool
    deny_code: str
    checks: tuple[PreconditionCheckResult, ...]


class WriteGuard:
    """Evaluates live electrical, mechanical, legal, and OEM-gate preconditions before any write."""

    def __init__(self, policy: WriteGuardPolicy | None = None) -> None:
        self._policy = policy or WriteGuardPolicy()

    @staticmethod
    def is_mutating_uds_service(sid: int, subfunction: int = 0x01) -> bool:
        """Mirror firmware/src/WriteGuard.cpp: 0x31 0x02 (stop) and 0x31 0x03 (poll) are safe while moving."""
        if sid in (0x2E, 0x34, 0x36, 0x3D):
            return True
        if sid == 0x31:
            return subfunction not in (0x02, 0x03)
        return False

    def evaluate_workflow(
        self,
        workflow: WorkflowDefinition,
        telemetry: VehicleTelemetry,
        *,
        previous_odometer_km: int = 0,
        target_odometer_km: int = 0,
        uds_subfunction: int = 0x01,
    ) -> WriteEvaluation:
        if not self.is_mutating_uds_service(workflow.uds_service, uds_subfunction):
            return WriteEvaluation(allowed=True, deny_code="ALLOWED", checks=())
        checks: list[PreconditionCheckResult] = []
        deny = "ALLOWED"

        def _record(label: str, ok: bool, measured: str, fix: str, code: str) -> None:
            nonlocal deny
            checks.append(PreconditionCheckResult(label, ok, measured, "" if ok else fix))
            if not ok and deny == "ALLOWED":
                deny = code

        # 1. Legal & regulatory boundary (LEG-2)
        if workflow.operation_class == WriteOperationClass.EMISSIONS_DISABLE:
            _record(
                "Emissions Compliance (LEG-2)",
                False,
                "Delete/Disable requested",
                "Emissions defeat routines are permanently blocked. Use legitimate replacement reset instead.",
                "EMISSIONS_DEFEAT_BLOCKED",
            )
        if workflow.operation_class == WriteOperationClass.CLUSTER_UPWARD_SYNC:
            upward_ok = target_odometer_km >= previous_odometer_km
            _record(
                "Cluster Upward Mileage Policy",
                upward_ok,
                f"{previous_odometer_km:,} -> {target_odometer_km:,} km",
                "Downward odometer rollback is blocked. Enter actual vehicle mileage >= previous value.",
                "ODOMETER_ROLLBACK_BLOCKED",
            )

        # 2. Honest OEM cryptographic gate check (LEG-4)
        oem_open = workflow.security_gate != SecurityGate.OEM_SFD2_SERMI
        _record(
            "OEM Security Gate",
            oem_open,
            workflow.security_gate.value,
            "Module requires signed OEM portal / SERMI session via J2534 or DoIP pass-through (no bypass).",
            "OEM_SERMI_REQUIRED",
        )

        # 3. Electrical Anti-Brick Guardian
        min_v = max(self._policy.min_vbat_mv, workflow.preconditions.min_vbat_mv)
        v_ok = min_v <= telemetry.vbat_mv <= self._policy.max_vbat_mv
        _record(
            f"Battery Voltage (>= {min_v / 1000:.1f} V)",
            v_ok,
            f"{telemetry.vbat_mv / 1000:.2f} V",
            f"Connect a regulated 13.5 V battery maintainer (currently {telemetry.vbat_mv / 1000:.2f} V).",
            "BATTERY_VOLTAGE_OUT_OF_RANGE",
        )
        sag_ok = telemetry.vbat_sag_mv_per_100ms <= self._policy.max_sag_mv_per_100ms
        _record(
            f"Voltage Stability (<= {self._policy.max_sag_mv_per_100ms} mV/100ms)",
            sag_ok,
            f"{telemetry.vbat_sag_mv_per_100ms} mV/100ms",
            "Battery sagging under load — shut off HVAC, headlights, and heated seats.",
            "BATTERY_SAG_TOO_FAST",
        )
        rip_ok = telemetry.ripple_mv_pp <= self._policy.max_ripple_mv_pp
        _record(
            f"Alternator / Charger Ripple (<= {self._policy.max_ripple_mv_pp} mVpp)",
            rip_ok,
            f"{telemetry.ripple_mv_pp} mVpp",
            "Excessive voltage ripple — switch from jump-starter to clean power supply.",
            "RIPPLE_TOO_HIGH",
        )

        # 4. Physical safety preconditions
        spd_ok = telemetry.speed_kmh <= workflow.preconditions.max_speed_kmh
        _record(
            "Vehicle Stationary (0 km/h)",
            spd_ok,
            f"{telemetry.speed_kmh} km/h",
            "Park vehicle, engage wheel chocks/parking brake, and ensure 0 km/h.",
            "VEHICLE_MOVING",
        )
        if workflow.preconditions.require_ignition_on:
            _record(
                "Ignition State (KL15 KOEO)",
                telemetry.ignition_on,
                "ON (KOEO)" if telemetry.ignition_on else "OFF",
                "Turn ignition ON (engine OFF) before running diagnostic routine.",
                "IGNITION_OFF",
            )
        if workflow.preconditions.require_hood_open:
            _record(
                "Hood Latch Switch (OEM Firewall)",
                telemetry.hood_open,
                "OPEN" if telemetry.hood_open else "CLOSED",
                "Pop the vehicle hood — gateway blocks coding/adaptations while hood is closed.",
                "HOOD_CLOSED",
            )
        temp_ok = telemetry.board_temp_c <= self._policy.max_board_temp_c
        _record(
            f"VCI Thermal Margin (<= {self._policy.max_board_temp_c} C)",
            temp_ok,
            f"{telemetry.board_temp_c} C",
            "SafeBridge VCI internal temperature too high — allow cooling.",
            "BOARD_OVERTEMP",
        )

        return WriteEvaluation(allowed=(deny == "ALLOWED"), deny_code=deny, checks=tuple(checks))
