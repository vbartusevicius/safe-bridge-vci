"""Interactive Stateful OBD-II / UDS / CAN-FD / DoIP Vehicle Emulator implementing VciTransport."""

from __future__ import annotations

import hashlib
import zlib
from dataclasses import dataclass, replace
from datetime import datetime, timezone

from safebridge.domain.hv_battery import (
    CellVoltageSample,
    CrashUnlockPath,
    HvBatterySnapshot,
    HvCrashLockStatus,
    evaluate_hv_battery_health,
)
from safebridge.domain.models import (
    DtcRecord,
    DtcSeverity,
    EcuDescriptor,
    RelayMuxMode,
    SecurityGate,
    SnapshotRecord,
    VehicleTelemetry,
)
from safebridge.domain.passthrough import (
    PassThroughPreflight,
    PassThroughProtocol,
    RomBackupSummary,
    evaluate_passthrough_preflight,
    recommended_protocol_for_bus,
    synthesize_cleanroom_rom_backup_spec,
)
from safebridge.domain.procedure import ProcedureHooks, ProcedureRunner, ProcedureSnapshot
from safebridge.domain.write_guard import WriteEvaluation, WriteGuard
from safebridge.oem.plugin import ManufacturerPlugin, ManufacturerRegistry, infer_ecu_roles
from safebridge.transport.interface import (
    EcuScanState,
    ScanSnapshot,
    VciTransport,
    WorkflowRunResult,
)


@dataclass
class _MutableEcuRuntime:
    responsive: bool
    coding_hex: str
    dtcs: list[DtcRecord]


class Obd2VehicleEmulator(VciTransport):
    """Stateful vehicle & SafeBridge VCI emulator with live fault injection and 32 MB Vault simulation."""

    def __init__(
        self,
        registry: ManufacturerRegistry,
        guard: WriteGuard | None = None,
        initial_plugin_id: str = "vag",
    ) -> None:
        self._registry = registry
        self._guard = guard or WriteGuard()
        self._snapshots: list[SnapshotRecord] = []
        self._bus_log: list[str] = []
        self._passthrough_enabled: bool = False
        self._passthrough_protocol: str = "J2534_DOIP"
        self._ecu_challenges: dict[str, str] = {}
        self._unlocked_ecus: dict[str, str] = {}
        self._procedure: ProcedureRunner | None = None
        self._proc_seq: int = 0
        self._settings: dict[str, object] = {
            "wifi_enabled": True,
            "wifi_mode": "AP",
            "wifi_ssid": "SafeBridge-VCI",
            "wifi_password": "safebridge-vci",
            "wifi_client_ssid": "",
            "wifi_client_password": "",
            "wifi_client_dhcp": True,
            "wifi_client_ip": "192.168.1.142",
            "wifi_channel": 6,
            "wifi_security": "WPA3-SAE",
            "wifi_ip": "192.168.4.1",
            "ble_enabled": True,
            "ble_name": "SafeBridge VCI",
            "ble_pairing": "Numeric Comparison",
            "usbc_mode": "DIAGNOSTICS",
            "bus_auto_detect": True,
            "ev_sleep_minutes": 5,
            "write_guard_min_v": 12.4,
            "buzzer_enabled": True,
            "led_brightness": "Medium",
            "stm32_fw_version": "1.0.0-evt",
            "esp32_fw_version": "1.0.0-evt",
        }
        self._telemetry = VehicleTelemetry(
            vbat_mv=12740,
            vbat_sag_mv_per_100ms=35,
            ripple_mv_pp=68,
            speed_kmh=0,
            board_temp_c=34,
            ignition_on=True,
            hood_open=True,
            relay_mux=RelayMuxMode.DEFAULT_TRIPLE_CAN_FD,
            usb_vbus_present=True,
        )
        self._vin = ""
        self._plugin: ManufacturerPlugin = self._registry.get("generic_obd2")
        self._manual_pack_override: bool = False
        self._ecu_state: dict[str, _MutableEcuRuntime] = {}
        self._hv_bench_mode: bool = False
        self._hv_bench_terminated_120r: bool = True
        self._hv_weak_cell_index: int | None = None
        self._hv_weak_cell_sag_mv: int = 0
        self._hv_isolation_kohm: float = 2850.0
        self._hv_crash_lock: bool = False
        self._hv_pyrofuse_intact: bool = True
        self._hv_hvil_closed: bool = True
        self._hv_last_load_a: float = 24.0
        self.load_vehicle_profile(initial_plugin_id)

    def transport_name(self) -> str:
        return "OBD2_EMULATOR_LIVE"

    def active_plugin(self) -> ManufacturerPlugin:
        return self._plugin

    def bus_log(self) -> tuple[str, ...]:
        return tuple(self._bus_log[-40:])

    def _log(self, line: str) -> None:
        ts = datetime.now(timezone.utc).strftime("%H:%M:%S")
        self._bus_log.append(f"[{ts}] {line}")

    def manual_pack_override(self) -> bool:
        return self._manual_pack_override

    def load_vehicle_profile(
        self,
        plugin_id: str,
        custom_vin: str | None = None,
        *,
        explicit_platform: bool = False,
        manual_override: bool = False,
    ) -> ScanSnapshot:
        plugin = (
            self._registry.get(plugin_id)
            if (explicit_platform or manual_override or not custom_vin)
            else self._registry.resolve_by_vin(custom_vin)
        )
        self._plugin = plugin
        if manual_override and self._vin:
            self._manual_pack_override = True
        else:
            self._vin = (custom_vin or plugin.metadata.sample_vin).strip().upper()
            self._manual_pack_override = False
        self._telemetry = replace(self._telemetry, relay_mux=plugin.metadata.default_mux_mode)
        self._ecu_state = {
            ecu.address: _MutableEcuRuntime(
                responsive=True,
                coding_hex=ecu.default_coding_hex,
                dtcs=list(ecu.sample_dtcs),
            )
            for ecu in plugin.ecu_topology()
        }
        self._ecu_challenges.clear()
        self._unlocked_ecus.clear()
        self._procedure = None
        self._hv_bench_mode = False
        self._hv_bench_terminated_120r = True
        self._hv_weak_cell_index = None
        self._hv_weak_cell_sag_mv = 0
        self._hv_isolation_kohm = 2850.0
        self._hv_crash_lock = False
        self._hv_pyrofuse_intact = True
        self._hv_hvil_closed = True
        self._hv_last_load_a = 24.0
        mode_tag = "MANUAL OVERRIDE" if self._manual_pack_override else "AUTO-DETECT"
        self._log(
            f"[{mode_tag}] VIN {self._vin} -> plugin '{plugin.metadata.id}' ({plugin.metadata.sample_model}); "
            f"mux={self._telemetry.relay_mux.value}"
        )
        return self.scan_vehicle()

    def autodetect_vehicle(self) -> ScanSnapshot:
        plugin = self._registry.resolve_by_vin(self._vin)
        return self.load_vehicle_profile(
            plugin.metadata.id,
            custom_vin=self._vin,
            explicit_platform=False,
            manual_override=False,
        )

    def passthrough_status(self) -> dict[str, object]:
        md = self._plugin.metadata
        return {
            "enabled": self._passthrough_enabled,
            "protocol": self._passthrough_protocol,
            "portal_name": md.oem_portal_name,
            "portal_url": md.oem_portal_url,
            "active_challenges": dict(self._ecu_challenges),
            "unlocked_ecus": dict(self._unlocked_ecus),
        }

    def set_passthrough_mode(self, enabled: bool, protocol: str = "J2534_DOIP") -> dict[str, object]:
        self._passthrough_enabled = bool(enabled)
        self._passthrough_protocol = protocol
        if enabled:
            self._settings["usbc_mode"] = "PASSTHROUGH_J2534_DOIP"
            self._log(
                f"PASSTHROUGH ENABLED ({protocol}, mux={self._telemetry.relay_mux.value}) — "
                "transparent OEM bridge active; VBAT >= 12.4 V guard stays armed"
            )
        else:
            self._settings["usbc_mode"] = "DIAGNOSTICS"
            self._log("PASSTHROUGH DISABLED — returned to standalone SafeBridge diagnostics")
        return self.passthrough_status()

    def get_settings(self) -> dict[str, object]:
        return dict(self._settings)

    def update_settings(self, patch: dict[str, object]) -> dict[str, object]:
        allowed = {
            "wifi_enabled", "wifi_mode", "wifi_ssid", "wifi_password",
            "wifi_client_ssid", "wifi_client_password", "wifi_client_dhcp", "wifi_client_ip",
            "wifi_channel", "wifi_security",
            "ble_enabled", "ble_name", "ble_pairing",
            "usbc_mode", "bus_auto_detect",
            "ev_sleep_minutes", "write_guard_min_v", "buzzer_enabled", "led_brightness",
        }
        for k, v in patch.items():
            if k in allowed:
                self._settings[k] = v
        if "usbc_mode" in patch:
            self._passthrough_enabled = str(patch["usbc_mode"]) == "PASSTHROUGH_J2534_DOIP"
        if patch.get("bus_auto_detect"):
            self._telemetry = replace(self._telemetry, relay_mux=self._plugin.metadata.default_mux_mode)
        safe_keys = {k: ("***" if "password" in k else patch[k]) for k in patch if k in allowed}
        self._log(f"SETTINGS updated: {safe_keys}")
        return self.get_settings()

    def scan_wifi_networks(self) -> list[dict[str, object]]:
        return [
            {"ssid": "Workshop-Bay-5G", "rssi": -54, "security": "WPA3-SAE"},
            {"ssid": "Garage-Diagnostics", "rssi": -63, "security": "WPA2-PSK"},
            {"ssid": "Office-Guest", "rssi": -76, "security": "WPA2-PSK"},
        ]

    def request_ecu_challenge(self, ecu_address: str) -> str:
        seed_input = f"{self._vin}:{ecu_address}:{len(self._ecu_challenges) + 1}".encode()
        challenge = hashlib.sha256(seed_input).hexdigest()[:32].upper()
        self._ecu_challenges[ecu_address] = challenge
        self._log(f"UDS 0x31 RequestChallenge ECU {ecu_address} -> {challenge}")
        return challenge

    def expected_demo_token(self, ecu_address: str) -> str:
        ch = self._ecu_challenges.get(ecu_address) or self.request_ecu_challenge(ecu_address)
        sig = hashlib.sha256(f"OEM-SIGNED-SERMI:{self._vin}:{ecu_address}:{ch}".encode()).hexdigest()[:24].upper()
        return f"SB-OEM-{sig}"

    def submit_unlock_token(self, ecu_address: str, token: str) -> tuple[bool, str]:
        ch = self._ecu_challenges.get(ecu_address)
        if not ch:
            return False, "Read ECU Challenge first before submitting a signed token."
        expected = self.expected_demo_token(ecu_address)
        clean = token.strip().upper()
        if clean != expected:
            self._log(f"UDS 0x31 UnlockToken REJECTED for {ecu_address} (invalid signature)")
            return False, "Token signature rejected by ECU (does not match active challenge)."
        self._unlocked_ecus[ecu_address] = "90 min session"
        self._log(f"UDS 0x31 UnlockToken ACCEPTED for {ecu_address} — 90 min authorized session active")
        return True, f"ECU {ecu_address} unlocked for 90 minutes via signed OEM token."

    def update_fault_controls(
        self,
        *,
        vbat_mv: int | None = None,
        vbat_sag_mv_per_100ms: int | None = None,
        ripple_mv_pp: int | None = None,
        speed_kmh: int | None = None,
        board_temp_c: int | None = None,
        ignition_on: bool | None = None,
        hood_open: bool | None = None,
        silent: bool = False,
    ) -> VehicleTelemetry:
        t = self._telemetry
        self._telemetry = VehicleTelemetry(
            vbat_mv=t.vbat_mv if vbat_mv is None else max(6000, min(32000, int(vbat_mv))),
            vbat_sag_mv_per_100ms=t.vbat_sag_mv_per_100ms
            if vbat_sag_mv_per_100ms is None
            else max(0, int(vbat_sag_mv_per_100ms)),
            ripple_mv_pp=t.ripple_mv_pp if ripple_mv_pp is None else max(0, int(ripple_mv_pp)),
            speed_kmh=t.speed_kmh if speed_kmh is None else max(0, min(250, int(speed_kmh))),
            board_temp_c=t.board_temp_c if board_temp_c is None else int(board_temp_c),
            ignition_on=t.ignition_on if ignition_on is None else bool(ignition_on),
            hood_open=t.hood_open if hood_open is None else bool(hood_open),
            relay_mux=t.relay_mux,
            usb_vbus_present=t.usb_vbus_present,
        )
        if not silent:
            self._log(
                f"FAULT_CTRL vbat={self._telemetry.vbat_mv}mV speed={self._telemetry.speed_kmh}km/h "
                f"ign={self._telemetry.ignition_on} hood={self._telemetry.hood_open}"
            )
        return self._telemetry

    def set_ecu_online(self, ecu_address: str, online: bool) -> bool:
        if ecu_address not in self._ecu_state:
            return False
        self._ecu_state[ecu_address].responsive = online
        self._log(f"ECU {ecu_address} set {'ONLINE' if online else 'OFFLINE (bus fault)'}")
        return True

    def inject_dtc(self, ecu_address: str, code: str, description: str, mil_on: bool = True) -> bool:
        if ecu_address not in self._ecu_state:
            return False
        rec = DtcRecord(
            ecu_address=ecu_address,
            code=code.strip().upper(),
            failure_type="00",
            severity=DtcSeverity.CONFIRMED,
            mil_on=mil_on,
            description=description,
        )
        self._ecu_state[ecu_address].dtcs.append(rec)
        self._log(f"INJECT DTC {rec.code} on {ecu_address}: {description}")
        return True

    def read_telemetry(self) -> VehicleTelemetry:
        return self._telemetry

    def scan_vehicle(self) -> ScanSnapshot:
        states: list[EcuScanState] = []
        for desc in self._plugin.ecu_topology():
            rt = self._ecu_state[desc.address]
            states.append(
                EcuScanState(
                    descriptor=desc,
                    responsive=rt.responsive,
                    active_coding_hex=rt.coding_hex,
                    dtcs=tuple(rt.dtcs) if rt.responsive else (),
                )
            )
        return ScanSnapshot(
            vin=self._vin,
            manufacturer_id=self._plugin.metadata.id,
            manufacturer_name=self._plugin.metadata.name,
            model_name=self._plugin.metadata.sample_model,
            ecus=tuple(states),
        )

    def clear_dtcs(self, ecu_address: str | None = None) -> int:
        cleared = 0
        for addr, rt in self._ecu_state.items():
            if ecu_address is not None and addr != ecu_address:
                continue
            if rt.responsive:
                cleared += len(rt.dtcs)
                rt.dtcs.clear()
        self._log(f"UDS 0x14 ClearDiagnosticInformation target={ecu_address or 'ALL'} -> cleared {cleared} DTC(s)")
        return cleared

    def set_relay_mux(self, mode: RelayMuxMode) -> RelayMuxMode:
        prev = self._telemetry.relay_mux
        self._telemetry = replace(self._telemetry, relay_mux=mode)
        self._log(f"RELAY_MUX {prev.value} -> {mode.value} (K1/K2 mutual-exclusion break-before-make 5 ms)")
        return mode

    def list_snapshots(self) -> tuple[SnapshotRecord, ...]:
        return tuple(self._snapshots)

    def get_snapshot(self, slot: int) -> SnapshotRecord | None:
        for rec in self._snapshots:
            if rec.slot == slot:
                return rec
        return None

    def delete_snapshot(self, slot: int) -> bool:
        for idx, rec in enumerate(self._snapshots):
            if rec.slot == slot:
                del self._snapshots[idx]
                self._log(f"DELETED backup #{slot} ({rec.ecu_address} {rec.block_id})")
                return True
        return False

    def evaluate_workflow(
        self,
        workflow_id: str,
        *,
        previous_odometer_km: int = 0,
        target_odometer_km: int = 0,
        uds_subfunction: int = 0x01,
    ) -> WriteEvaluation:
        wf = self._find_workflow(workflow_id)
        effective_wf = (
            replace(wf, security_gate=wf.security_gate.__class__("UDS_SEED_KEY"))
            if wf.ecu_address in self._unlocked_ecus
            else wf
        )
        return self._guard.evaluate_workflow(
            effective_wf,
            self._telemetry,
            previous_odometer_km=previous_odometer_km,
            target_odometer_km=target_odometer_km,
            uds_subfunction=uds_subfunction,
        )

    def _merged_live_values(self, live_values: dict[str, float] | None = None) -> dict[str, float]:
        merged: dict[str, float] = {
            "vbat_v": self._telemetry.vbat_mv / 1000.0,
            "vbat_ripple_mv": float(self._telemetry.ripple_mv_pp),
            "speed_kmh": float(self._telemetry.speed_kmh),
            "board_temp_c": float(self._telemetry.board_temp_c),
            "rpm": 780.0 if self._telemetry.ignition_on else 0.0,
            "coolant_c": 88.0 if self._telemetry.ignition_on else 25.0,
            "throttle_pct": 4.0 if self._telemetry.ignition_on else 0.0,
            "egt_c": 240.0 if self._telemetry.ignition_on else 35.0,
            "hv_isolation_kohm": float(self._hv_isolation_kohm),
            "hv_pack_current_a": float(self._hv_last_load_a),
            "hv_cell_delta_mv": round(12.0 + float(self._hv_weak_cell_sag_mv) * 0.62, 1),
        }
        if live_values:
            merged.update(live_values)
            # Keep emulator speed/vbat/hv_isolation authoritative when manually overridden via fault controls
            merged["speed_kmh"] = float(self._telemetry.speed_kmh)
            merged["vbat_v"] = self._telemetry.vbat_mv / 1000.0
            merged["hv_isolation_kohm"] = float(self._hv_isolation_kohm)
        return merged

    def active_procedure(self) -> ProcedureSnapshot | None:
        return self._procedure.snapshot() if self._procedure is not None else None

    def start_procedure(
        self,
        workflow_id: str,
        *,
        previous_odometer_km: int = 0,
        target_odometer_km: int = 0,
        params: dict[str, str] | None = None,
        live_values: dict[str, float] | None = None,
    ) -> ProcedureSnapshot:
        wf = self._find_workflow(workflow_id)
        if params and "target_odometer_km" in params:
            try:
                target_odometer_km = int(params["target_odometer_km"])
            except ValueError:
                pass
        rt = self._ecu_state.get(wf.ecu_address)
        if rt is None or not rt.responsive:
            raise ValueError(f"ECU {wf.ecu_address} is offline or unresponsive.")

        if self._procedure is not None and self._procedure.is_active:
            self._procedure.abort("Superseded by new procedure")

        self._proc_seq += 1
        session_id = f"proc-{self._proc_seq:03d}"

        def _eval_guard(subfn: int) -> WriteEvaluation:
            return self.evaluate_workflow(
                workflow_id,
                previous_odometer_km=previous_odometer_km,
                target_odometer_km=target_odometer_km,
                uds_subfunction=subfn,
            )

        def _save_backup() -> tuple[int, str]:
            prev_hex = rt.coding_hex
            slot = self._save_snapshot(wf.ecu_address, wf.coding_block_id, prev_hex, f"Pre-{wf.id}")
            return slot, prev_hex

        def _commit_write(sub_tag: str) -> str:
            written_hex = wf.new_coding_hex
            if params:
                encoded = "".join(
                    f"{ord(c):02X}" for c in "|".join(f"{k}={v}" for k, v in sorted(params.items()))[:8]
                )
                if encoded:
                    written_hex = encoded[:16]
            rt.coding_hex = written_hex
            self._log(
                f"PROCEDURE WRITE '{wf.id}' on {wf.ecu_address} ({sub_tag}) -> {written_hex}"
            )
            return written_hex

        hooks = ProcedureHooks(
            evaluate_guard=_eval_guard,
            save_backup=_save_backup,
            commit_write=_commit_write,
            clear_ecu_dtcs=lambda: self.clear_dtcs(wf.ecu_address),
            log_bus=self._log,
        )
        self._procedure = ProcedureRunner(session_id, wf, hooks, params=params)
        return self._procedure.start(self._telemetry, self._merged_live_values(live_values))

    def confirm_procedure(self, live_values: dict[str, float] | None = None) -> ProcedureSnapshot:
        if self._procedure is None:
            raise ValueError("No active guided procedure session.")
        return self._procedure.confirm_user_step(self._telemetry, self._merged_live_values(live_values))

    def tick_procedure(self, dt_s: float, live_values: dict[str, float] | None = None) -> ProcedureSnapshot | None:
        if self._procedure is None or not self._procedure.is_active:
            return self.active_procedure()
        return self._procedure.tick(dt_s, self._telemetry, self._merged_live_values(live_values))

    def abort_procedure(self, reason: str = "Aborted by technician") -> ProcedureSnapshot | None:
        if self._procedure is None:
            return None
        return self._procedure.abort(reason)

    def clear_procedure(self) -> None:
        if self._procedure is not None and self._procedure.is_active:
            self._procedure.abort("Cleared by technician")
        self._procedure = None

    def execute_workflow(
        self,
        workflow_id: str,
        *,
        previous_odometer_km: int = 0,
        target_odometer_km: int = 0,
        params: dict[str, str] | None = None,
    ) -> WorkflowRunResult:
        wf = self._find_workflow(workflow_id)
        if params and "target_odometer_km" in params:
            try:
                target_odometer_km = int(params["target_odometer_km"])
            except ValueError:
                pass
        ev = self.evaluate_workflow(
            workflow_id,
            previous_odometer_km=previous_odometer_km,
            target_odometer_km=target_odometer_km,
        )
        if not ev.allowed:
            self._log(f"WRITE_GUARD BLOCKED '{wf.id}' ({ev.deny_code})")
            return WorkflowRunResult(False, ev.deny_code, f"Blocked by WriteGuard: {ev.deny_code}", None, None, None)

        rt = self._ecu_state.get(wf.ecu_address)
        if rt is None or not rt.responsive:
            return WorkflowRunResult(False, "ECU_UNRESPONSIVE", f"ECU {wf.ecu_address} is offline.", None, None, None)

        # Auto-commit mandatory pre-write Snapshot Vault record before mutating ECU state
        prev_hex = rt.coding_hex
        written_hex = wf.new_coding_hex
        if params:
            encoded = "".join(f"{ord(c):02X}" for c in "|".join(f"{k}={v}" for k, v in sorted(params.items()))[:8])
            if encoded:
                written_hex = encoded[:16]
        slot = self._save_snapshot(wf.ecu_address, wf.coding_block_id, prev_hex, f"Pre-{wf.id}")
        rt.coding_hex = written_hex
        rt.dtcs.clear()
        param_note = f" params={params}" if params else ""
        self._log(
            f"EXECUTED '{wf.id}' on {wf.ecu_address} (UDS 0x{wf.uds_service:02X}){param_note}: "
            f"Vault slot #{slot} saved ({prev_hex}) -> wrote {written_hex}"
        )
        return WorkflowRunResult(
            True,
            "ALLOWED",
            f"Snapshot #{slot} verified & '{wf.title}' completed (wrote {written_hex}).",
            slot,
            prev_hex,
            written_hex,
        )

    def rollback_snapshot(self, slot: int) -> WorkflowRunResult:
        rec = self.get_snapshot(slot)
        if rec is None:
            return WorkflowRunResult(False, "SLOT_NOT_FOUND", f"Backup #{slot} not found.", None, None, None)
        rt = self._ecu_state.get(rec.ecu_address)
        if rt is None or not rt.responsive:
            return WorkflowRunResult(False, "ECU_UNRESPONSIVE", f"ECU {rec.ecu_address} offline.", None, None, None)
        if self._telemetry.vbat_mv < 12400 or self._telemetry.speed_kmh > 0:
            return WorkflowRunResult(
                False,
                "WRITE_GUARD_LOCKED",
                "Rollback requires VBAT >= 12.4 V and 0 km/h stationary.",
                None,
                None,
                None,
            )
        prev_hex = rt.coding_hex
        rt.coding_hex = rec.payload_hex
        self._log(f"ROLLBACK Vault slot #{slot} -> restored {rec.ecu_address} {prev_hex} -> {rec.payload_hex}")
        return WorkflowRunResult(
            True,
            "ALLOWED",
            f"Restored ECU {rec.ecu_address} from Vault slot #{slot} (CRC {rec.crc32_hex}).",
            slot,
            prev_hex,
            rec.payload_hex,
        )

    def simulate_stm32_an2606_ota(self, image_size_bytes: int) -> list[str]:
        chunks = max(1, (image_size_bytes + 255) // 256)
        trace = [
            "1. ESP32-C6 asserts IO14 -> MCU_BOOT0=1 (R29/R30 fail-safe bias holds U2 powered)",
            "2. ESP32-C6 pulses IO15 -> MCU_NRST LOW 10 ms -> STM32H735 enters immutable AN2606 ROM",
            "3. USART1 (PA9/PA10) 0x7F sync -> 0x79 ACK received",
            "4. AN3155 0x44 Global Mass Erase -> 0x79 ACK",
            f"5. Programmed {image_size_bytes} bytes in {chunks} x 256-byte XOR-verified chunks -> 0x79 ACK",
            "6. Mandatory 0x11 Readback Verification -> 100% byte match",
            "7. IO14 -> BOOT0=0 + NRST pulse -> STM32H735 booted into new firmware (32 MB Vault untouched)",
        ]
        self._log(f"AN2606 OTA simulated ({image_size_bytes} B, {chunks} chunks) -> OK")
        return trace

    def _find_workflow(self, workflow_id: str):
        for wf in self._plugin.workflows():
            if wf.id == workflow_id:
                return wf
        raise KeyError(f"Workflow '{workflow_id}' not found in plugin '{self._plugin.metadata.id}'")

    def inspect_uploaded_backup(self, doc: dict[str, object]) -> dict[str, object]:
        required = ("vin", "ecu_address", "block_id", "payload_hex", "crc32_hex")
        missing = [k for k in required if not doc.get(k)]
        if missing:
            return {"valid": False, "error": f"Invalid backup file: missing {', '.join(missing)}"}

        payload_hex = str(doc["payload_hex"]).strip().upper()
        calc_crc = f"0x{(zlib.crc32(payload_hex.encode('ascii')) & 0xFFFFFFFF):08X}"
        calc_sha = hashlib.sha256(payload_hex.encode("ascii")).hexdigest()
        crc_ok = str(doc["crc32_hex"]).strip().lower() == calc_crc.lower()
        sha_present = bool(doc.get("sha256"))
        sha_ok = (not sha_present) or (str(doc["sha256"]).strip().lower() == calc_sha)
        integrity_ok = crc_ok and sha_ok

        ecu_addr = str(doc["ecu_address"]).strip()
        vin_file = str(doc["vin"]).strip().upper()
        vin_match = vin_file == self._vin
        rt = self._ecu_state.get(ecu_addr)
        desc = next((e for e in self._plugin.ecu_topology() if e.address == ecu_addr), None)
        ecu_online = rt is not None and rt.responsive
        hw_match = (not doc.get("hw_part")) or (desc is not None and str(doc["hw_part"]) == desc.hw_part)

        return {
            "valid": integrity_ok,
            "error": "" if integrity_ok else "Checksum mismatch — file is corrupted or modified!",
            "integrity_ok": integrity_ok,
            "vin_match": vin_match,
            "hw_match": hw_match,
            "ecu_online": ecu_online,
            "file_vin": vin_file,
            "vehicle_vin": self._vin,
            "ecu_address": ecu_addr,
            "block_id": str(doc["block_id"]),
            "backup_coding_hex": payload_hex,
            "current_coding_hex": rt.coding_hex if rt else "N/A",
            "crc32_hex": calc_crc,
            "sha256": calc_sha,
            "hw_part": str(doc.get("hw_part", "")),
            "reason": str(doc.get("reason", "Uploaded backup")),
        }

    def upload_and_restore_backup(
        self,
        doc: dict[str, object],
        *,
        restore_to_ecu: bool = False,
        allow_vin_mismatch: bool = False,
    ) -> WorkflowRunResult:
        info = self.inspect_uploaded_backup(doc)
        if not info["valid"]:
            return WorkflowRunResult(False, "CHECKSUM_INVALID", str(info["error"]), None, None, None)

        ecu_addr = str(info["ecu_address"])
        block_id = str(info["block_id"])
        payload_hex = str(info["backup_coding_hex"])
        reason = f"Imported ({info['reason']})"
        imported_slot = self._save_snapshot(
            ecu_addr,
            block_id,
            payload_hex,
            reason,
            vin_override=str(info["file_vin"]),
        )
        if not restore_to_ecu:
            self._log(f"IMPORTED backup file -> slot #{imported_slot} ({ecu_addr} {payload_hex})")
            return WorkflowRunResult(
                True, "ALLOWED", f"Imported verified backup into slot #{imported_slot}.", imported_slot, None, payload_hex
            )

        if not info["vin_match"] and not allow_vin_mismatch:
            return WorkflowRunResult(
                False,
                "VIN_MISMATCH",
                f"File VIN ({info['file_vin']}) does not match vehicle VIN ({self._vin}). Confirm override to restore.",
                imported_slot,
                None,
                None,
            )
        if not info["ecu_online"]:
            return WorkflowRunResult(False, "ECU_UNRESPONSIVE", f"ECU {ecu_addr} is offline.", imported_slot, None, None)
        if self._telemetry.vbat_mv < 12400 or self._telemetry.speed_kmh > 0:
            return WorkflowRunResult(
                False,
                "WRITE_GUARD_LOCKED",
                "Restore requires VBAT >= 12.4 V and 0 km/h stationary.",
                imported_slot,
                None,
                None,
            )
        rt = self._ecu_state[ecu_addr]
        prev_hex = rt.coding_hex
        # Safety-first: archive the ECU's current coding before overwriting with uploaded file!
        pre_slot = self._save_snapshot(ecu_addr, block_id, prev_hex, "Pre-upload-restore")
        rt.coding_hex = payload_hex
        self._log(
            f"UPLOAD_RESTORE {ecu_addr}: saved prior state #{pre_slot} ({prev_hex}) -> restored uploaded {payload_hex}"
        )
        return WorkflowRunResult(
            True,
            "ALLOWED",
            f"Saved current state (#{pre_slot}) & restored uploaded backup to {ecu_addr} ({payload_hex}).",
            pre_slot,
            prev_hex,
            payload_hex,
        )

    def _save_snapshot(
        self,
        ecu_addr: str,
        block_id: str,
        payload_hex: str,
        reason: str,
        *,
        vin_override: str | None = None,
        backup_type: str = "ECU_CODING_BLOCK",
    ) -> int:
        slot = max((s.slot for s in self._snapshots), default=-1) + 1
        clean_hex = payload_hex.strip().upper()
        crc = zlib.crc32(clean_hex.encode("ascii")) & 0xFFFFFFFF
        sha = hashlib.sha256(clean_hex.encode("ascii")).hexdigest()
        desc = next((e for e in self._plugin.ecu_topology() if e.address == ecu_addr), None)
        rec = SnapshotRecord(
            slot=slot,
            vin=vin_override or self._vin,
            ecu_address=ecu_addr,
            block_id=block_id,
            payload_hex=clean_hex,
            timestamp_iso=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            crc32_hex=f"0x{crc:08X}",
            reason=reason,
            manufacturer_id=self._plugin.metadata.id,
            hw_part=desc.hw_part if desc else "",
            sw_version=desc.sw_version if desc else "",
            cal_id=desc.cal_id if desc else "",
            sha256=sha,
            backup_type=backup_type,
        )
        self._snapshots.append(rec)
        return slot

    # ------------------------------------------------------------------
    # Tier 1 / Tier 2: Offline HV Battery Health, Load-Sag & Bench Mode
    # ------------------------------------------------------------------

    def hv_bms_ecu(self) -> EcuDescriptor | None:
        return next((e for e in self._plugin.ecu_topology() if "HV_BMS" in infer_ecu_roles(e)), None)

    def hv_fault_state(self) -> dict[str, object]:
        return {
            "bench_mode": self._hv_bench_mode,
            "bench_terminated_120r": self._hv_bench_terminated_120r,
            "weak_cell_index": self._hv_weak_cell_index,
            "weak_cell_sag_mv": self._hv_weak_cell_sag_mv,
            "isolation_kohm": self._hv_isolation_kohm,
            "crash_lock": self._hv_crash_lock,
            "pyrofuse_intact": self._hv_pyrofuse_intact,
            "hvil_closed": self._hv_hvil_closed,
        }

    def update_hv_fault_controls(
        self,
        *,
        weak_cell_index: int | None = None,
        clear_weak_cell: bool = False,
        weak_cell_sag_mv: int | None = None,
        isolation_kohm: float | None = None,
        crash_lock: bool | None = None,
        pyrofuse_intact: bool | None = None,
        hvil_closed: bool | None = None,
        bench_mode: bool | None = None,
        bench_terminated_120r: bool | None = None,
    ) -> dict[str, object]:
        if clear_weak_cell:
            self._hv_weak_cell_index = None
            self._hv_weak_cell_sag_mv = 0
        elif weak_cell_index is not None:
            self._hv_weak_cell_index = max(1, int(weak_cell_index))
        if weak_cell_sag_mv is not None:
            self._hv_weak_cell_sag_mv = max(0, min(600, int(weak_cell_sag_mv)))
            if self._hv_weak_cell_sag_mv > 0 and self._hv_weak_cell_index is None:
                self._hv_weak_cell_index = 42
        if isolation_kohm is not None:
            self._hv_isolation_kohm = max(0.0, float(isolation_kohm))
        if crash_lock is not None:
            self._hv_crash_lock = bool(crash_lock)
        if pyrofuse_intact is not None:
            self._hv_pyrofuse_intact = bool(pyrofuse_intact)
        if hvil_closed is not None:
            self._hv_hvil_closed = bool(hvil_closed)
        if bench_mode is not None:
            self._hv_bench_mode = bool(bench_mode)
        if bench_terminated_120r is not None:
            self._hv_bench_terminated_120r = bool(bench_terminated_120r)
        self._log(
            f"HV_FAULT_CTRL iso={self._hv_isolation_kohm:.0f}kOhm weak_cell={self._hv_weak_cell_index} "
            f"sag={self._hv_weak_cell_sag_mv}mV crash={self._hv_crash_lock} pyro={self._hv_pyrofuse_intact}"
        )
        return self.hv_fault_state()

    def set_hv_bench_mode(self, enabled: bool, terminated_120r: bool = True) -> dict[str, object]:
        self._hv_bench_mode = bool(enabled)
        self._hv_bench_terminated_120r = bool(terminated_120r)
        if enabled:
            self._telemetry = replace(self._telemetry, relay_mux=RelayMuxMode.DEFAULT_TRIPLE_CAN_FD)
            self._log(
                f"HV BENCH PACK MODE ENABLED (direct BMS polling, 120R={'OK' if terminated_120r else 'MISSING'})"
            )
        else:
            self._log("HV BENCH PACK MODE DISABLED — returned to in-vehicle OBD-II topology")
        return self.hv_fault_state()

    def _hv_pack_profile(self, bms: EcuDescriptor) -> tuple[str, int, int, float, int]:
        """Return (chemistry, cell_count, cells_per_module, nominal_ah, rest_nominal_mv)."""
        pid = self._plugin.metadata.id
        if pid == "mitsubishi_can_uds":
            return "GS Yuasa LEV46 Li-Ion (80S1P)", 80, 8, 46.0, 3865
        if pid == "byd_e_platform_3":
            return "BYD Blade LFP (96S1P)", 96, 12, 138.0, 3315
        if pid == "renault_nissan_cmf":
            return "AESC / LG NMC (96S2P)", 96, 8, 112.0, 3840
        if pid == "gm_global_a_swcan":
            return "LG Chem NMC (96S3P)", 96, 12, 52.0, 3850
        if "800v" in pid or "taycan" in pid:
            return "800 V High-Nickel NMC (192S → 96 Monitored Groups)", 96, 8, 111.0, 3890
        return f"Automotive Traction Li-Ion ({bms.short_code} · 96S)", 96, 8, 120.0, 3860

    def read_hv_battery_snapshot(self, *, load_current_a: float | None = None) -> HvBatterySnapshot | None:
        bms = self.hv_bms_ecu()
        if bms is None:
            return None
        chemistry, cell_count, per_mod, nom_ah, base_mv = self._hv_pack_profile(bms)
        soh_pid = next((p for p in bms.sample_pids if "soh" in p.name.lower()), None)
        soh_pct = float(soh_pid.value) if soh_pid else 94.2
        load_a = self._hv_last_load_a if load_current_a is None else float(load_current_a)
        load_factor = max(0.25, min(2.0, load_a / 80.0))

        cells: list[CellVoltageSample] = []
        for idx in range(1, cell_count + 1):
            mod = ((idx - 1) // per_mod) + 1
            spread = ((idx * 7) % 13) - 6  # deterministic ±6 mV healthy spread
            rest_mv = base_mv + spread
            base_sag = int(round((14 + (idx % 5)) * load_factor))
            ir_mohm = round(1.8 + ((idx % 4) * 0.12), 2)
            temp_c = round(26.2 + ((mod % 4) * 0.7), 1)
            if self._hv_weak_cell_index == idx and self._hv_weak_cell_sag_mv > 0:
                rest_mv -= int(round(self._hv_weak_cell_sag_mv * 0.62))
                base_sag += self._hv_weak_cell_sag_mv
                ir_mohm = round(ir_mohm + (self._hv_weak_cell_sag_mv * 0.045), 2)
                temp_c = round(temp_c + 3.4, 1)
            cells.append(
                CellVoltageSample(
                    cell_index=idx,
                    module_index=mod,
                    rest_mv=rest_mv,
                    load_mv=max(2500, rest_mv - base_sag),
                    internal_resistance_mohm=ir_mohm,
                    temp_c=temp_c,
                )
            )

        srs_has_dtcs = any(
            "SRS" in infer_ecu_roles(e) and len(self._ecu_state[e.address].dtcs) > 0
            for e in self._plugin.ecu_topology()
        )
        if not self._hv_crash_lock:
            unlock_path = CrashUnlockPath.NONE
            crash_summary = "No crash event latched; HV contactors permitted."
        elif bms.security_gate == SecurityGate.OEM_SFD2_SERMI or self._plugin.metadata.id in (
            "bmw_g_u_series_doip",
            "mercedes_w205_w213_doip",
            "mercedes_eva2_eq",
            "porsche_992_9y0_taycan_doip",
        ):
            unlock_path = CrashUnlockPath.OEM_PASSTHROUGH_REQUIRED
            crash_summary = (
                "Cryptographically locked HV crash controller — replace fired pyrofuse & unlock via official "
                f"{self._plugin.metadata.oem_portal_name} J2534/DoIP pass-through."
            )
        else:
            unlock_path = CrashUnlockPath.CLEAN_ROOM_UDS
            crash_summary = (
                "Crash flag latched — after physical pyrofuse replacement & >= 500 kOhm isolation check, "
                "run Guided Post-Crash HV Triage workflow."
            )

        crash = HvCrashLockStatus(
            crash_flag_set=self._hv_crash_lock,
            pyrofuse_intact=self._hv_pyrofuse_intact,
            hvil_closed=self._hv_hvil_closed,
            isolation_kohm=self._hv_isolation_kohm,
            airbag_dtcs_present=srs_has_dtcs,
            unlock_path=unlock_path,
            summary=crash_summary,
        )
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        return evaluate_hv_battery_health(
            vin=self._vin,
            platform_id=self._plugin.metadata.id,
            model_name=self._plugin.metadata.sample_model,
            chemistry=chemistry,
            bms_address=bms.address,
            bms_sw_version=bms.sw_version,
            pack_current_a=load_a,
            soc_pct=68.4,
            soh_pct=soh_pct,
            nominal_capacity_ah=nom_ah,
            ac_charge_count=412,
            dc_fast_charge_count=38,
            bench_mode=self._hv_bench_mode,
            bench_bus_terminated_120r=self._hv_bench_terminated_120r,
            cells=tuple(cells),
            crash_status=crash,
            timestamp_iso=ts,
        )

    def run_hv_load_sag_test(self) -> tuple[HvBatterySnapshot, int]:
        self._hv_last_load_a = 140.0
        snap = self.read_hv_battery_snapshot(load_current_a=140.0)
        if snap is None:
            raise ValueError("Active vehicle platform does not have an HV traction battery BMS.")
        payload_hex = snap.report_sha256[:32].upper()
        slot = self._save_snapshot(
            snap.bms_address,
            "0xF45B",
            payload_hex,
            f"HV Load-Sag Certificate ({snap.health_verdict.value}, Δ{snap.load_delta_mv}mV)",
            backup_type="HV_BATTERY_HEALTH_CERT",
        )
        self._log(
            f"HV LOAD-SAG TEST on {snap.bms_address}: SOH={snap.soh_pct}% restΔ={snap.rest_delta_mv}mV "
            f"loadΔ={snap.load_delta_mv}mV iso={snap.isolation_kohm:.0f}kOhm -> Vault #{slot}"
        )
        return snap, slot

    # ------------------------------------------------------------------
    # Tier 3: Anti-Brick J2534 / DoIP Preflight & Pre-Flash ROM Vault
    # ------------------------------------------------------------------

    def passthrough_preflight(self, protocol: str | None = None) -> PassThroughPreflight:
        md = self._plugin.metadata
        if protocol:
            proto = PassThroughProtocol(protocol)
        else:
            bms = self.hv_bms_ecu()
            ref_ecu = bms or self._plugin.ecu_topology()[0]
            proto = recommended_protocol_for_bus(ref_ecu.bus)
        min_v_mv = int(round(float(self._settings.get("write_guard_min_v", 12.4)) * 1000))
        return evaluate_passthrough_preflight(
            self._telemetry,
            proto,
            md.oem_portal_name,
            md.oem_portal_url,
            default_mux=md.default_mux_mode,
            min_vbat_mv=min_v_mv,
        )

    def backup_ecu_rom(self, ecu_address: str) -> RomBackupSummary:
        ecu = next((e for e in self._plugin.ecu_topology() if e.address == ecu_address), None)
        if ecu is None:
            raise KeyError(f"ECU '{ecu_address}' not found in platform '{self._plugin.metadata.id}'.")
        rt = self._ecu_state.get(ecu_address)
        if rt is None or not rt.responsive:
            raise ValueError(f"ECU {ecu_address} is offline or unresponsive.")
        pf = self.passthrough_preflight(recommended_protocol_for_bus(ecu.bus).value)
        if not pf.ready:
            raise ValueError(f"Pre-flash ROM backup blocked by Anti-Brick Guard: {pf.deny_code}")

        read_proto, size_b, mcu_hint, chk_scheme, digest_hex, notes = synthesize_cleanroom_rom_backup_spec(
            self._vin, ecu, self._plugin.metadata.id
        )
        slot = self._save_snapshot(
            ecu.address,
            "ROM_0x000000",
            digest_hex,
            f"Pre-Flash Full ROM Archive ({size_b // 1024} KB · {ecu.short_code})",
            backup_type="ECU_FULL_ROM_IMAGE",
        )
        rec = self.get_snapshot(slot)
        assert rec is not None
        self._log(
            f"ROM BACKUP [{ecu.short_code} {ecu.address}] via {read_proto} ({size_b} B) -> Vault #{slot} CRC {rec.crc32_hex}"
        )
        return RomBackupSummary(
            slot=slot,
            vin=self._vin,
            ecu_address=ecu.address,
            ecu_short_code=ecu.short_code,
            read_protocol=read_proto,
            size_bytes=size_b,
            crc32_hex=rec.crc32_hex,
            sha256=rec.sha256,
            checksum_scheme=chk_scheme,
            checksum_verified=True,
            mcu_hint=mcu_hint,
            notes=notes,
        )
