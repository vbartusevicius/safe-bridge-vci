"""Tests for the Interactive UDS 0x31 Guided Calibration State Machine across all supported OEMs."""

from __future__ import annotations

import json
import sys
import threading
import urllib.request
from pathlib import Path

SOFTWARE_ROOT = Path(__file__).resolve().parents[1]
if str(SOFTWARE_ROOT) not in sys.path:
    sys.path.insert(0, str(SOFTWARE_ROOT))

from safebridge.domain.models import ProcedurePhase  # noqa: E402
from safebridge.oem.plugin import ManufacturerRegistry  # noqa: E402
from safebridge.server.app import create_server  # noqa: E402
from safebridge.transport.emulator import Obd2VehicleEmulator  # noqa: E402


def test_all_platform_packs_inherit_interactive_procedures() -> None:
    reg = ManufacturerRegistry.default_registry()
    interactive_packs = 0
    total_interactive_wfs = 0
    for plugin in reg.list_all():
        guided = [w for w in plugin.workflows() if w.procedure_steps]
        if guided:
            interactive_packs += 1
            total_interactive_wfs += len(guided)

    # Every major vehicle pack (30+ of 37 platforms) automatically gets interactive procedures via templates/overrides
    assert interactive_packs >= 30
    assert total_interactive_wfs >= 100

    # Verify explicit cross-brand inheritance (e.g., BMW G-series EPB, Ford IPMA, Honda MPC, GM CASE, Volvo FSM, Porsche PDK)
    volvo_p3 = {w.id: w for w in reg.get("volvo_p3").workflows()}
    assert len(volvo_p3["volvo_fsm_adas_cal"].procedure_steps) == 6
    bmw_g = {w.id: w for w in reg.get("bmw_g_u_series_doip").workflows()}
    assert any(w.procedure_steps for w in bmw_g.values() if "epb" in w.id or "dsc" in w.id)
    gm_gb = {w.id: w for w in reg.get("gm_global_b_ultium_doip").workflows()}
    assert len(gm_gb["gm_gb_crank_variation"].procedure_steps) >= 7


def test_volvo_p3_fsm_dynamic_camera_road_calibration() -> None:
    reg = ManufacturerRegistry.default_registry()
    emu = Obd2VehicleEmulator(reg, initial_plugin_id="volvo_p3")

    # Cannot start stationary 0x31 0x01 while moving
    emu.update_fault_controls(speed_kmh=40)
    blocked = emu.start_procedure("volvo_fsm_adas_cal")
    assert blocked.phase == ProcedurePhase.FAILED
    assert "VEHICLE_MOVING" in blocked.result_message

    # Park at 0 km/h -> start cleanly, saves Vault snapshot, pauses for ignition/glass confirm
    emu.update_fault_controls(speed_kmh=0, vbat_mv=12700, ignition_on=True)
    snap = emu.start_procedure("volvo_fsm_adas_cal")
    assert snap.phase == ProcedurePhase.WAITING_USER
    assert snap.current_step_id == "volvo_ign_prep"
    assert snap.guidance == ""  # no duplicate guidance text when criteria are already met
    assert snap.vault_slot == 0

    # Confirm glass & KOEO -> arms UDS 0x31 0x01 AND enters LIVE_POLL directly (zero button presses while driving!)
    snap = emu.confirm_procedure()
    assert snap.phase == ProcedurePhase.PAUSED_CRITERIA
    assert snap.current_step_id == "road_poll"
    assert snap.allow_while_moving is True
    assert "60 km/h" in snap.guidance
    assert snap.step_progress_pct == 0.0

    # Drive at 85 km/h for 3.0 s -> progresses halfway, emits 0x31 0x03 polls & 0x3E TesterPresent while moving!
    emu.update_fault_controls(speed_kmh=85)
    for _ in range(30):
        snap = emu.tick_procedure(0.1, {"speed_kmh": 85.0, "vbat_v": 14.1, "rpm": 2100.0})
    assert snap is not None
    assert snap.phase == ProcedurePhase.POLLING_ECU
    assert 45.0 <= snap.step_progress_pct <= 55.0
    assert snap.poll_count >= 2
    assert snap.tester_present_count >= 1

    # Slow down for traffic (20 km/h) -> pauses WITHOUT losing progress!
    emu.update_fault_controls(speed_kmh=20)
    snap = emu.tick_procedure(0.5, {"speed_kmh": 20.0, "vbat_v": 13.9})
    assert snap is not None and snap.phase == ProcedurePhase.PAUSED_CRITERIA
    assert snap.step_progress_pct >= 45.0

    # Resume 80 km/h until convergence -> completes cleanly & clears DTCs
    emu.update_fault_controls(speed_kmh=80)
    for _ in range(35):
        snap = emu.tick_procedure(0.1, {"speed_kmh": 80.0, "vbat_v": 14.1})
    assert snap is not None and snap.phase == ProcedurePhase.COMPLETED
    assert snap.overall_progress_pct == 100.0


def test_ford_ipma_and_honda_sensing_road_speed_bands() -> None:
    reg = ManufacturerRegistry.default_registry()

    # Ford FNV2 IPMA requires >= 64 km/h (40 mph) — arms 0x31 0x01 and enters road_poll directly
    ford_emu = Obd2VehicleEmulator(reg, initial_plugin_id="ford_fnv2_canfd")
    snap = ford_emu.start_procedure("ford_ipma_camera_cal")
    assert snap.phase == ProcedurePhase.WAITING_USER
    snap = ford_emu.confirm_procedure()  # arms 0x31 0x01 -> enters road_poll immediately
    assert snap.phase == ProcedurePhase.PAUSED_CRITERIA
    assert snap.allow_while_moving is True

    ford_emu.update_fault_controls(speed_kmh=55)
    snap = ford_emu.tick_procedure(0.5, {"speed_kmh": 55.0})
    assert snap is not None and snap.phase == ProcedurePhase.PAUSED_CRITERIA  # below 64 km/h

    ford_emu.update_fault_controls(speed_kmh=78)
    for _ in range(65):
        snap = ford_emu.tick_procedure(0.1, {"speed_kmh": 78.0})
    assert snap is not None and snap.phase == ProcedurePhase.COMPLETED

    # Honda Sensing Multipurpose Camera requires 72–112 km/h (45–70 mph)
    honda_emu = Obd2VehicleEmulator(reg, initial_plugin_id="honda_can_uds")
    honda_emu.start_procedure("honda_sensing_camera_aim")
    snap = honda_emu.confirm_procedure()
    assert snap.phase == ProcedurePhase.PAUSED_CRITERIA and snap.allow_while_moving is True

    honda_emu.update_fault_controls(speed_kmh=120)
    snap = honda_emu.tick_procedure(0.5, {"speed_kmh": 120.0})
    assert snap is not None and snap.phase == ProcedurePhase.PAUSED_CRITERIA  # above 112 km/h max

    honda_emu.update_fault_controls(speed_kmh=92)
    for _ in range(65):
        snap = honda_emu.tick_procedure(0.1, {"speed_kmh": 92.0})
    assert snap is not None and snap.phase == ProcedurePhase.COMPLETED


def test_epb_pause_for_pad_swap_and_porsche_4stage() -> None:
    reg = ManufacturerRegistry.default_registry()
    emu = Obd2VehicleEmulator(reg, initial_plugin_id="porsche_991_981_970_958")
    emu.update_fault_controls(vbat_mv=12800, speed_kmh=0)

    snap = emu.start_procedure("porsche_epb_4stage_pad_service")
    # Automatically checked preconditions, backed up EPB53, started Assembly retract, now polling retract
    assert snap.phase == ProcedurePhase.POLLING_ECU
    assert snap.current_step_id == "s1_poll"

    for _ in range(32):
        snap = emu.tick_procedure(0.1, {"speed_kmh": 0.0})
    assert snap is not None and snap.phase == ProcedurePhase.WAITING_USER
    assert snap.current_step_id == "s2_airgap"

    # Technician swaps pads & sets air gap within 0.2 mm -> clicks Continue
    snap = emu.confirm_procedure()
    assert snap.phase == ProcedurePhase.WAITING_USER
    assert snap.current_step_id == "s3_grind_confirm"

    # Simulate battery sagging below 12.5 V while swapping pads -> stays safely in WAITING_USER so tech can reconnect charger!
    emu.update_fault_controls(vbat_mv=11800)
    snap = emu.confirm_procedure()
    assert snap.phase == ProcedurePhase.WAITING_USER
    assert "BATTERY_VOLTAGE_OUT_OF_RANGE" in snap.guidance

    # Reconnect charger (12.8 V) -> retry Continue succeeds and runs Stage 4 final calibration
    emu.update_fault_controls(vbat_mv=12800)
    snap = emu.confirm_procedure()
    assert snap.phase == ProcedurePhase.POLLING_ECU
    assert snap.current_step_id == "s4_poll"
    for _ in range(32):
        snap = emu.tick_procedure(0.1, {"speed_kmh": 0.0})
    assert snap is not None and snap.phase == ProcedurePhase.COMPLETED


def test_abs_hydraulic_bleed_interactive_corners() -> None:
    reg = ManufacturerRegistry.default_registry()
    emu = Obd2VehicleEmulator(reg, initial_plugin_id="vag_mqb")
    emu.update_fault_controls(vbat_mv=12800, speed_kmh=0, hood_open=True)
    bleed_id = next(w.id for w in emu.active_plugin().workflows() if w.template_id == "abs_hydraulic_bleed")

    snap = emu.start_procedure(bleed_id)
    assert snap.phase == ProcedurePhase.WAITING_USER and snap.current_step_id == "prep_lf"

    snap = emu.confirm_procedure()
    assert snap.phase == ProcedurePhase.POLLING_ECU and snap.current_step_id == "bleed_lf_poll"
    for _ in range(32):
        snap = emu.tick_procedure(0.1, {"speed_kmh": 0.0})
    assert snap is not None and snap.phase == ProcedurePhase.WAITING_USER and snap.current_step_id == "prep_rf"

    snap = emu.confirm_procedure()
    assert snap.phase == ProcedurePhase.POLLING_ECU and snap.current_step_id == "bleed_rf_poll"
    for _ in range(32):
        snap = emu.tick_procedure(0.1, {"speed_kmh": 0.0})
    assert snap is not None and snap.phase == ProcedurePhase.WAITING_USER and snap.current_step_id == "finish_bleed"

    snap = emu.confirm_procedure()
    assert snap.phase == ProcedurePhase.COMPLETED


def test_gm_case_crank_variation_throttle_snap_and_coolant_gate() -> None:
    reg = ManufacturerRegistry.default_registry()
    emu = Obd2VehicleEmulator(reg, initial_plugin_id="gm_global_b_ultium_doip")
    emu.update_fault_controls(vbat_mv=12700, speed_kmh=0)

    # Cold engine (55 C) -> cannot confirm prep_driver until coolant >= 70 C
    snap = emu.start_procedure("gm_gb_crank_variation", live_values={"coolant_c": 55.0, "rpm": 800.0})
    assert snap.phase == ProcedurePhase.WAITING_USER
    snap = emu.confirm_procedure(live_values={"coolant_c": 55.0, "rpm": 800.0})
    assert snap.phase == ProcedurePhase.WAITING_USER and "70" in snap.guidance

    # Engine warmed to 82 C -> confirms & arms CKP learn -> waits for RPM snap >= 3600
    snap = emu.confirm_procedure(live_values={"coolant_c": 82.0, "rpm": 800.0})
    assert snap.phase == ProcedurePhase.PAUSED_CRITERIA and snap.current_step_id == "throttle_snap"

    # Idle RPM stays paused
    snap = emu.tick_procedure(0.5, {"coolant_c": 82.0, "rpm": 850.0, "speed_kmh": 0.0})
    assert snap is not None and snap.phase == ProcedurePhase.PAUSED_CRITERIA

    # Driver snaps throttle to fuel cut-off (3850 RPM) -> PEAK_EVENT advances immediately to key-off 15 s prompt!
    snap = emu.tick_procedure(0.1, {"coolant_c": 82.0, "rpm": 3850.0, "speed_kmh": 0.0})
    assert snap is not None and snap.phase == ProcedurePhase.WAITING_USER and snap.current_step_id == "ign_commit"

    snap = emu.confirm_procedure(live_values={"coolant_c": 82.0, "rpm": 780.0})
    assert snap.phase == ProcedurePhase.COMPLETED


def test_toyota_linear_solenoid_aborts_if_vehicle_moves() -> None:
    reg = ManufacturerRegistry.default_registry()
    emu = Obd2VehicleEmulator(reg, initial_plugin_id="toyota_tnga_hybrid_canfd")
    emu.update_fault_controls(vbat_mv=12800, speed_kmh=0)

    snap = emu.start_procedure("toyota_linear_solenoid_learn")
    assert snap.phase == ProcedurePhase.WAITING_USER
    snap = emu.confirm_procedure()
    assert snap.phase == ProcedurePhase.POLLING_ECU

    # Progress partway at 0 km/h
    for _ in range(10):
        snap = emu.tick_procedure(0.1, {"speed_kmh": 0.0})
    assert snap is not None and snap.phase == ProcedurePhase.POLLING_ECU

    # Vehicle moves -> abort_on_violation=True MUST send 0x31 0x02 & fail safely!
    emu.update_fault_controls(speed_kmh=5)
    snap = emu.tick_procedure(0.1, {"speed_kmh": 5.0})
    assert snap is not None and snap.phase == ProcedurePhase.FAILED
    assert "C1345" in snap.result_message
    assert any("0x31 0x02 StopRoutine" in line for line in emu.bus_log())


def test_porsche_pdk_3stage_sequential_and_manual_abort_preserves_backup() -> None:
    reg = ManufacturerRegistry.default_registry()
    emu = Obd2VehicleEmulator(reg, initial_plugin_id="porsche_991_981_970_958")
    emu.update_fault_controls(vbat_mv=12800, speed_kmh=0)

    snap = emu.start_procedure("porsche_pdk_3stage_teach_in")
    assert snap.phase == ProcedurePhase.WAITING_USER and snap.vault_slot == 0
    snap = emu.confirm_procedure()
    assert snap.current_step_id == "s1_poll"

    # Run all 3 sequential stages (0x20 -> 0x22 -> 0x21)
    for _ in range(110):
        snap = emu.tick_procedure(0.1, {"speed_kmh": 0.0})
    assert snap is not None and snap.phase == ProcedurePhase.COMPLETED
    log_txt = "\n".join(emu.bus_log())
    assert "0x20" in log_txt and "0x22" in log_txt and "0x21" in log_txt

    # Now test manual abort mid-routine on DPF regen -> sends 0x31 0x02 and keeps Vault snapshot intact
    volvo_emu = Obd2VehicleEmulator(reg, initial_plugin_id="volvo_p3")
    dpf_id = next(w.id for w in volvo_emu.active_plugin().workflows() if w.template_id == "dpf_stationary_forced_regen")
    volvo_emu.start_procedure(dpf_id, live_values={"coolant_c": 85.0, "rpm": 800.0})
    snap = volvo_emu.confirm_procedure(live_values={"coolant_c": 85.0, "rpm": 800.0})
    assert snap.phase == ProcedurePhase.POLLING_ECU
    aborted = volvo_emu.abort_procedure("Smoke spotted near exhaust")
    assert aborted is not None and aborted.phase == ProcedurePhase.ABORTED
    assert aborted.vault_slot == 0
    assert len(volvo_emu.list_snapshots()) == 1
    assert any("0x31 0x02 StopRoutine" in line for line in volvo_emu.bus_log())


def test_http_api_guided_procedure_end_to_end() -> None:
    server, state = create_server("127.0.0.1", 0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    try:
        def _post(path: str, payload: dict) -> dict:
            req = urllib.request.Request(
                f"{base}{path}",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            return json.loads(urllib.request.urlopen(req).read().decode("utf-8"))

        # Default vehicle is Volvo P3 -> start Volvo FSM Dynamic Camera Calibration over HTTP
        st = _post("/api/v1/procedure/start", {"workflow_id": "volvo_fsm_adas_cal"})
        assert st["procedure"]["phase"] == "WAITING_USER"
        assert st["procedure"]["current_step_id"] == "volvo_ign_prep"

        c1 = _post("/api/v1/procedure/confirm", {})
        assert c1["procedure"]["current_step_id"] == "road_poll"
        assert c1["procedure"]["phase"] == "PAUSED_CRITERIA"
        assert c1["procedure"]["allow_while_moving"] is True

        # GET /api/v1/procedure/status & live payload expose active procedure
        polled = json.loads(urllib.request.urlopen(f"{base}/api/v1/procedure/status").read().decode("utf-8"))
        assert polled["procedure"]["workflow_id"] == "volvo_fsm_adas_cal"

        # Switching back to IDLE_BAY after manual speed override MUST clear manual speed override!
        _post("/api/v1/emulator/faults", {"speed_kmh": 75})
        _post("/api/v1/drive/scenario", {"scenario": "IDLE_BAY"})
        state.tick_once(0.1)
        assert state.emulator.read_telemetry().speed_kmh == 0

        # Abort cleanly over HTTP and clear summary
        ab = _post("/api/v1/procedure/abort", {"reason": "Test abort"})
        assert ab["procedure"]["phase"] == "ABORTED"
        cl = _post("/api/v1/procedure/clear", {})
        assert cl["ok"] and cl["state"]["procedure"] is None
    finally:
        state.stop()
        server.shutdown()
        server.server_close()
